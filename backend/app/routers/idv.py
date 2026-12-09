"""Verificación de identidad (IDV/KYC): documento + prueba de vida.

Flujo con el proveedor «local» (sin servicios externos):
1. El usuario captura en la app el anverso y el reverso de su documento y una selfie
   con prueba de vida, y los envía juntos a `POST /api/idv/sessions`.
2. La sesión queda `in_review`: la aprueba o rechaza un supervisor
   (`POST /api/idv/sessions/{session_id}/decision`) o un proveedor externo vía
   `POST /api/idv/webhook` (firma HMAC-SHA256, idempotente).
3. El estado queda en `users.idv_status`: pending → in_review → approved | rejected.
   Un rechazo no bloquea reintentar: se crea una sesión nueva y queda todo trazado.

Privacidad:
- Las capturas se guardan SOLO en `settings.upload_dir/idv/<sesión>/` del servidor.
- Nunca van a la bitácora, a los logs ni a las respuestas JSON (solo metadatos).
- El webhook no lleva imágenes: session_id + estado + motivo.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import INTERNAL_ROLES, get_current_user, log_event, require_roles
from app.db.models import IdvSession, Role, User
from app.db.session import get_db
from app.schemas import (
    IdvArtifactOut,
    IdvDecisionIn,
    IdvSessionOut,
    IdvSessionStartedOut,
    IdvStatusOut,
)
from app.services.idv_provider import (
    FINAL_STATUSES,
    new_session_id,
    next_status,
    normalize_status,
    parse_event,
    signature_valid,
)
from app.services.verification import FileRejected, FileInfo, validate_file

router = APIRouter(prefix="/api/idv", tags=["idv"])
internal = require_roles(*INTERNAL_ROLES)
supervisor = require_roles(Role.supervisor)

ARTIFACT_KINDS = ("anverso", "reverso", "selfie")
_MEDIA_TYPE = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
_JPEG_MAGIC, _PNG_MAGIC = b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"
MAX_SIGNALS = 12  # señales de prueba de vida aceptadas por petición


def _max_image_bytes() -> int:
    return max(1, settings.idv_max_image_mb) * 1024 * 1024


def _sniff_image(content: bytes) -> str | None:
    """Extensión canónica según la firma REAL del archivo (el nombre se ignora)."""
    if content.startswith(_JPEG_MAGIC):
        return ".jpg"
    if content.startswith(_PNG_MAGIC):
        return ".png"
    return None


def _clean_signals(raw: str) -> dict[str, str]:
    """Señales de prueba de vida declaradas por la app: recortadas y limitadas."""
    try:
        data = json.loads(raw or "{}")
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        raise HTTPException(status_code=422, detail="Señales de prueba de vida no válidas") from None
    return {str(k)[:30]: str(v)[:30] for k, v in list(data.items())[:MAX_SIGNALS]}


async def _read_capture(upload: UploadFile, kind: str) -> tuple[bytes, FileInfo]:
    """Lee y valida una captura: imagen real (por firma) y dentro del límite de tamaño."""
    limit = _max_image_bytes()
    content = await upload.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(
            status_code=413,
            detail=f"La captura «{kind}» supera {settings.idv_max_image_mb} MB",
        )
    sniff = _sniff_image(content)
    if sniff is None:
        raise HTTPException(status_code=415, detail=f"La captura «{kind}» no es una imagen JPG o PNG válida")
    try:
        # validate_file revalida la firma, la decodificación y las «bombas de imagen».
        info = validate_file(f"captura{sniff}", content)
    except FileRejected as exc:
        raise HTTPException(status_code=exc.status, detail=f"Captura «{kind}»: {exc.message}") from None
    return content, info


def _apply_decision(db: Session, session: IdvSession, incoming: str, reason: str, decided_by: str) -> str | None:
    """Aplica una transición a la sesión y la refleja en la cuenta. None = sin cambio."""
    new_status = next_status(session.status, incoming)
    if new_status is None:
        return None
    now = datetime.now(timezone.utc)
    session.status = new_status
    session.reason = reason or None
    session.decided_by = decided_by[:50]
    session.decided_at = now
    user = db.get(User, session.user_id)
    # Solo se refleja en la cuenta si esta sigue siendo SU sesión más reciente.
    if user is not None and user.idv_session_id == session.session_id:
        user.idv_status = new_status
        user.idv_reason = reason or None
        user.idv_decided_at = now
    return new_status


def _session_out(session: IdvSession, user: User | None) -> IdvSessionOut:
    return IdvSessionOut(
        id=session.id,
        session_id=session.session_id,
        user_id=session.user_id,
        username=user.username if user else "",
        provider=session.provider,
        status=session.status,
        reason=session.reason,
        decided_by=session.decided_by,
        decided_at=session.decided_at,
        created_at=session.created_at,
        artifacts=[IdvArtifactOut(**a) for a in (session.artifacts or [])],
        liveness=session.liveness or {},
    )


@router.post("/sessions", response_model=IdvSessionStartedOut, status_code=201)
async def start_session(
    anverso: UploadFile = File(...),
    reverso: UploadFile = File(...),
    selfie: UploadFile = File(...),
    liveness_signals: str = Form(default="{}"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Inicia la sesión de verificación con las capturas del usuario y la deja en revisión."""
    if user.idv_status == "in_review" and user.idv_session_id:
        raise HTTPException(
            status_code=409,
            detail="Ya tienes una verificación en revisión. Espera el resultado antes de iniciar otra.",
        )
    signals = _clean_signals(liveness_signals)
    captures = [
        (kind, *await _read_capture(upload, kind))
        for kind, upload in (("anverso", anverso), ("reverso", reverso), ("selfie", selfie))
    ]

    sid = new_session_id()
    folder = Path(settings.upload_dir) / "idv" / sid
    folder.mkdir(parents=True, exist_ok=True)
    artifacts: list[dict] = []
    for kind, content, info in captures:
        stored = folder / f"{kind}{info.suffix}"  # nunca se usa el nombre original en disco
        stored.write_bytes(content)
        artifacts.append({"kind": kind, "filename": stored.name, "size": info.size, "sha256": info.sha256})

    db.add(IdvSession(
        session_id=sid, user_id=user.id, provider=settings.idv_provider,
        status="in_review", artifacts=artifacts, liveness=signals,
    ))
    user.idv_status = "in_review"
    user.idv_provider = settings.idv_provider
    user.idv_session_id = sid
    user.idv_decided_at = None
    user.idv_reason = None
    db.commit()
    # En la bitácora solo van el recorte del id y el conteo, jamás las imágenes.
    log_event(db, user, "IDV_SESION_INICIADA", f"sesion={sid[:12]}… imagenes={len(artifacts)}")
    return IdvSessionStartedOut(session_id=sid, status="in_review", idv_status="in_review")


@router.get("/status", response_model=IdvStatusOut)
def my_status(user: User = Depends(get_current_user)):
    """Estado de la verificación de identidad del usuario autenticado."""
    return IdvStatusOut(
        idv_status=user.idv_status or "pending",
        provider=user.idv_provider,
        session_id=user.idv_session_id,
        decided_at=user.idv_decided_at,
        reason=user.idv_reason,
    )


@router.post("/webhook")
async def webhook(request: Request, db: Session = Depends(get_db)):
    """Recibe la decisión del proveedor de verificación.

    - Exige firma HMAC-SHA256 válida del cuerpo crudo (`X-IDV-Signature`); sin secreto
      configurado responde 503 y con firma inválida 401 (queda en la bitácora).
    - Es idempotente: un reenvío del mismo evento responde 200 sin cambiar nada y un
      evento tardío o contradictorio nunca revierte una decisión final.
    """
    secret = settings.idv_webhook_secret
    if not secret:
        raise HTTPException(status_code=503, detail="Webhook no configurado (falta IDV_WEBHOOK_SECRET)")
    raw = await request.body()
    if not signature_valid(raw, secret, request.headers.get("x-idv-signature")):
        log_event(db, None, "IDV_WEBHOOK_RECHAZADO", "firma inválida")
        raise HTTPException(status_code=401, detail="Firma del webhook inválida")
    try:
        event = parse_event(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=422, detail="Cuerpo del webhook no válido") from None

    session_id = str(event.get("session_id") or "")
    incoming = normalize_status(event.get("status"))
    reason = str(event.get("reason") or "")[:300]
    if not session_id or incoming is None:
        raise HTTPException(status_code=422, detail="Faltan session_id o un status reconocible")

    session = db.scalar(select(IdvSession).where(IdvSession.session_id == session_id))
    if session is None:
        raise HTTPException(status_code=404, detail="Sesión no encontrada")

    applied = _apply_decision(db, session, incoming, reason, decided_by=f"webhook:{settings.idv_provider}")
    db.commit()
    if applied is None:
        # Reenvío o evento tardío: se confirma que ya está resuelto, sin duplicar en la bitácora.
        return {"ok": True, "status": session.status, "deduplicated": True}
    log_event(db, None, "IDV_WEBHOOK_PROCESADO", f"sesion={session_id[:12]}… estado={applied}")
    return {"ok": True, "status": applied, "deduplicated": False}


@router.get("/sessions", response_model=list[IdvSessionOut])
def list_sessions(
    limit: int = 50,
    db: Session = Depends(get_db),
    _: User = Depends(internal),
):
    """Listado de sesiones para el panel de supervisión (metadatos, sin imágenes)."""
    rows = list(db.scalars(
        select(IdvSession).order_by(IdvSession.created_at.desc()).limit(min(max(limit, 1), 200))
    ))
    users: dict[int, User] = {}
    if rows:
        ids = {r.user_id for r in rows}
        users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))}
    return [_session_out(s, users.get(s.user_id)) for s in rows]


@router.get("/sessions/{session_id}/artifacts/{kind}")
def read_artifact(
    session_id: str,
    kind: str,
    db: Session = Depends(get_db),
    user: User = Depends(internal),
):
    """Evidencia de una sesión (solo personal interno). Cada consulta queda en la bitácora."""
    if kind not in ARTIFACT_KINDS:
        raise HTTPException(status_code=404, detail="Pieza de evidencia no reconocida")
    session = db.scalar(select(IdvSession).where(IdvSession.session_id == session_id))
    if session is None:
        raise HTTPException(status_code=404, detail="Sesión no encontrada")
    meta = next((a for a in (session.artifacts or []) if a.get("kind") == kind), None)
    if meta is None:
        raise HTTPException(status_code=404, detail="Evidencia no disponible")
    path = Path(settings.upload_dir) / "idv" / session.session_id / str(meta["filename"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Archivo de evidencia no encontrado")
    log_event(db, user, "IDV_EVIDENCIA_CONSULTADA", f"sesion={session_id[:12]}… pieza={kind}")
    return FileResponse(path, media_type=_MEDIA_TYPE.get(path.suffix, "application/octet-stream"))


@router.post("/sessions/{session_id}/decision", response_model=IdvSessionOut)
def decide_session(
    session_id: str,
    body: IdvDecisionIn,
    db: Session = Depends(get_db),
    user: User = Depends(supervisor),
):
    """Decisión humana (supervisor) sobre una sesión: aprueba o rechaza con motivo."""
    session = db.scalar(select(IdvSession).where(IdvSession.session_id == session_id))
    if session is None:
        raise HTTPException(status_code=404, detail="Sesión no encontrada")
    if session.status in FINAL_STATUSES:
        raise HTTPException(status_code=409, detail="Esta sesión ya tiene una decisión final")
    applied = _apply_decision(db, session, body.decision, body.reason.strip(), decided_by=user.username)
    db.commit()
    if applied is None:  # p. ej. sesión «pending» sin evidencia en un proveedor externo futuro
        raise HTTPException(status_code=409, detail="La sesión no admite esta decisión en su estado actual")
    log_event(db, user, "IDV_DECISION", f"sesion={session_id[:12]}… estado={body.decision}")
    return _session_out(session, db.get(User, session.user_id))