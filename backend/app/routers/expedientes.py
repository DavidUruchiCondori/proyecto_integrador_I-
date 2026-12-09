import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.security import INTERNAL_ROLES, STAFF_ROLES, get_current_user, log_event, require_roles
from app.db.models import Document, Expediente, Family, Role, User
from app.db.session import get_db
from app.schemas import (
    DocumentOut,
    ExpedienteCreate,
    ExpedienteDetail,
    ExpedienteSummary,
    FamilyOut,
    OcrSummary,
    RequirementOut,
    RequirementsSummary,
    VerifyOut,
)
from app.services.audit import recompute_status
from app.services.ocr import extract_document_text
from app.services.rejap import get_rejap_client
from app.services.requirements import (
    REQUIREMENT_BY_KEY,
    REQUIREMENTS,
    analyze_document,
    evaluate_expediente,
    evaluate_requirement,
    summarize,
)
from app.services.verification import WARN, Check, FileRejected, validate_file

router = APIRouter(prefix="/api", tags=["expedientes"])

staff = require_roles(*STAFF_ROLES)
staff_or_family = require_roles(*STAFF_ROLES, Role.familia)
internal = require_roles(*INTERNAL_ROLES)
anyone = Depends(get_current_user)
MAX_READ_BYTES = 10 * 1024 * 1024  # se lee un byte de más para detectar archivos mayores al límite


def _get_expediente(db: Session, expediente_id: int, user: User) -> Expediente:
    exp = db.get(Expediente, expediente_id)
    # Una familia solo accede a SU expediente. Para las demás se responde 404 (no se revela que existen).
    if exp is None or (user.role == Role.familia and exp.family_id != user.family_id):
        raise HTTPException(status_code=404, detail="Expediente no encontrado")
    return exp


def _summary(exp: Expediente, viewer: User) -> ExpedienteSummary:
    results = evaluate_expediente(exp.documents)
    return ExpedienteSummary(
        id=exp.id,
        family=FamilyOut.model_validate(exp.family),
        status=exp.status,
        # El resultado de la consulta REJAP es reservado: no se muestra a la familia.
        rejap_status="reservado" if viewer.role == Role.familia else exp.rejap_status,
        created_at=exp.created_at,
        requirements=RequirementsSummary(**summarize(results)),
    )


def _detail(exp: Expediente, viewer: User) -> ExpedienteDetail:
    results = evaluate_expediente(exp.documents)
    base = _summary(exp, viewer)
    reserved = viewer.role == Role.familia
    return ExpedienteDetail(
        **base.model_dump(),
        requirement_results=[RequirementOut(**r.__dict__) for r in results],
        documents=[DocumentOut.model_validate(d) for d in sorted(exp.documents, key=lambda d: d.uploaded_at, reverse=True)],
        rejap_reference=None if reserved else exp.rejap_reference,
        rejap_checked_at=None if reserved else exp.rejap_checked_at,
        audit_started_at=exp.audit_started_at,
        audit_completed_at=exp.audit_completed_at,
        validated_by=exp.validated_by,
        validated_at=exp.validated_at,
    )


@router.get("/public/requirements")
def public_requirements():
    """Información pública (sin sesión) para la portada: qué documentos se piden y cómo obtenerlos."""
    return [{"key": r.key, "label": r.label, "guide": r.guide_dict()} for r in REQUIREMENTS]


@router.get("/requirements")
def list_requirements(_: User = anyone):
    return [{"key": r.key, "label": r.label, "guide": r.guide_dict()} for r in REQUIREMENTS]


@router.get("/families", response_model=list[FamilyOut])
def list_families(db: Session = Depends(get_db), _: User = Depends(internal)):
    return list(db.scalars(select(Family).order_by(Family.code)))


@router.get("/expedientes", response_model=list[ExpedienteSummary])
def list_expedientes(db: Session = Depends(get_db), user: User = anyone):
    query = select(Expediente).order_by(Expediente.created_at.desc())
    if user.role == Role.familia:
        query = query.where(Expediente.family_id == user.family_id)
    return [_summary(e, user) for e in db.scalars(query)]


@router.post("/expedientes", response_model=ExpedienteDetail, status_code=201)
def create_expediente(
    body: ExpedienteCreate, db: Session = Depends(get_db), user: User = Depends(staff_or_family)
):
    if user.role == Role.familia:
        if body.family_id != user.family_id:
            raise HTTPException(status_code=403, detail="Solo puedes abrir el expediente de tu propia familia")
        if db.scalar(select(Expediente).where(Expediente.family_id == user.family_id)) is not None:
            raise HTTPException(status_code=409, detail="Tu familia ya tiene un expediente abierto")
    family = db.get(Family, body.family_id)
    if family is None:
        raise HTTPException(status_code=404, detail="Familia no encontrada")
    if db.scalar(select(Expediente).where(Expediente.family_id == family.id)) is not None:
        raise HTTPException(status_code=409, detail="Esa familia ya tiene un expediente abierto")
    exp = Expediente(
        family_id=family.id,
        manual_baseline_minutes=settings.manual_audit_baseline_minutes,
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)
    log_event(db, user, "EXPEDIENTE_CREADO", f"expediente={exp.id} familia={family.code}")
    return _detail(exp, user)


@router.get("/expedientes/{expediente_id}", response_model=ExpedienteDetail)
def get_expediente(expediente_id: int, db: Session = Depends(get_db), user: User = anyone):
    exp = _get_expediente(db, expediente_id, user)
    log_event(db, user, "EXPEDIENTE_CONSULTADO", f"expediente={exp.id}")
    return _detail(exp, user)


def _safe_filename(raw: str | None) -> str:
    """Solo el nombre (sin carpetas), sin caracteres de control y de a lo sumo 200 caracteres (límite de la columna).

    Se conserva el final del nombre para no perder la extensión, que es lo que valida `validate_file`.
    """
    name = Path((raw or "documento").replace("\\", "/")).name
    name = "".join(ch for ch in name if ch.isprintable()).strip() or "documento"
    return name if len(name) <= 200 else name[:150] + "…" + name[-49:]


def _clean(text: str) -> str:
    """PostgreSQL no admite el carácter NUL en columnas de texto."""
    return text.replace("\x00", "")


def _duplicate_checks(db: Session, sha256: str, doc_type: str, expediente_id: int | None) -> list[Check]:
    """Avisa si el mismo archivo (misma huella) ya existe en otro tipo de documento u otro expediente."""
    checks: list[Check] = []
    for other in db.scalars(select(Document).where(Document.sha256 == sha256)):
        if expediente_id is not None and other.expediente_id == expediente_id:
            if other.doc_type != doc_type:
                label = REQUIREMENT_BY_KEY.get(other.doc_type)
                checks.append(Check(
                    "archivo_repetido", WARN,
                    f"El mismo archivo ya se cargó como «{label.label if label else other.doc_type}»",
                ))
        else:
            # Mensaje genérico: no se revela a qué expediente pertenece el otro archivo.
            checks.append(Check(
                "archivo_repetido_externo", WARN,
                "Este archivo ya aparece en otro expediente: el personal técnico lo revisará",
            ))
    unique: dict[str, Check] = {c.code: c for c in checks}
    return list(unique.values())


@router.post("/expedientes/{expediente_id}/documents", response_model=ExpedienteDetail)
async def upload_document(
    expediente_id: int,
    doc_type: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(staff_or_family),
):
    exp = _get_expediente(db, expediente_id, user)
    if exp.status == "validado":
        raise HTTPException(status_code=409, detail="El expediente ya fue validado y no admite cambios")
    if doc_type not in REQUIREMENT_BY_KEY:
        raise HTTPException(status_code=422, detail="Tipo de documento no reconocido")

    original = _safe_filename(file.filename)
    content = await file.read(MAX_READ_BYTES + 1)
    try:
        info = validate_file(original, content)
    except FileRejected as exc:
        log_event(db, user, "DOCUMENTO_RECHAZADO", f"expediente={exp.id} tipo={doc_type} motivo={exc.message}")
        raise HTTPException(status_code=exc.status, detail=exc.message) from None

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored = upload_dir / f"{uuid.uuid4().hex}{info.suffix}"  # nunca se usa el nombre original en disco
    stored.write_bytes(content)

    ocr = await run_in_threadpool(extract_document_text, stored)
    analysis = analyze_document(ocr.text, ocr.confidence, ocr.entities)
    upload_checks = _duplicate_checks(db, info.sha256, doc_type, exp.id)

    doc = Document(
        expediente_id=exp.id,
        doc_type=doc_type,
        filename=original,
        stored_path=str(stored),
        extracted_text=_clean(ocr.text),
        extracted_fields={k: _clean(v) for k, v in analysis.fields.items()},
        confidence=ocr.confidence,
        ocr_engine=ocr.engine,
        uploaded_by=user.username,
        sha256=info.sha256,
        verification={
            "detected_type": analysis.detected_type,
            "type_scores": analysis.type_scores,
            "field_confidence": analysis.field_confidence,
            "checks": [c.as_dict() for c in upload_checks],
            "ocr_pages": ocr.pages,
        },
    )
    db.add(doc)
    # El reloj de auditoría mide el trabajo del personal: no corre cuando solo sube documentos la familia.
    if exp.audit_started_at is None and user.role != Role.familia:
        exp.audit_started_at = datetime.now(timezone.utc)
    db.flush()
    db.refresh(exp)
    recompute_status(exp, evaluate_expediente(exp.documents))
    db.commit()
    log_event(db, user, "DOCUMENTO_CARGADO", f"expediente={exp.id} tipo={doc_type} motor={ocr.engine}")
    db.refresh(exp)
    return _detail(exp, user)


@router.post("/documents/verify", response_model=VerifyOut)
async def verify_document(
    doc_type: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(staff_or_family),
):
    """Verifica un archivo SIN guardarlo: ideal para probar el OCR y las validaciones.

    Devuelve lo que la plataforma leyó (texto, campos, confianza) y las comprobaciones
    que aplicaría. No modifica ningún expediente ni conserva el archivo.
    """
    requirement = REQUIREMENT_BY_KEY.get(doc_type)
    if requirement is None:
        raise HTTPException(status_code=422, detail="Tipo de documento no reconocido")

    original = _safe_filename(file.filename)
    content = await file.read(MAX_READ_BYTES + 1)
    try:
        info = validate_file(original, content)
    except FileRejected as exc:
        log_event(db, user, "DOCUMENTO_RECHAZADO", f"preverificación tipo={doc_type} motivo={exc.message}")
        raise HTTPException(status_code=exc.status, detail=exc.message) from None

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"upload{info.suffix}"
        path.write_bytes(content)
        ocr = await run_in_threadpool(extract_document_text, path)

    analysis = analyze_document(ocr.text, ocr.confidence, ocr.entities)
    upload_checks = _duplicate_checks(db, info.sha256, doc_type, None)
    probe = SimpleNamespace(
        id=None, doc_type=doc_type, uploaded_at=datetime.now(timezone.utc),
        extracted_text=ocr.text, extracted_fields=analysis.fields, confidence=ocr.confidence,
        verification={
            "detected_type": analysis.detected_type,
            "field_confidence": analysis.field_confidence,
            "checks": [c.as_dict() for c in upload_checks],
        },
    )
    result = evaluate_requirement(requirement, [probe])
    detected = REQUIREMENT_BY_KEY.get(analysis.detected_type) if analysis.detected_type else None
    log_event(db, user, "DOCUMENTO_PREVERIFICADO", f"tipo={doc_type} motor={ocr.engine} estado={result.status}")
    return VerifyOut(
        filename=original,
        sha256=info.sha256,
        size=info.size,
        declared_type=doc_type,
        declared_label=requirement.label,
        detected_type=analysis.detected_type,
        detected_label=detected.label if detected else None,
        type_scores=analysis.type_scores,
        ocr=OcrSummary(
            engine=ocr.engine, confidence=ocr.confidence, pages=ocr.pages,
            characters=len(ocr.text), text_preview=ocr.text[:1500],
        ),
        fields=analysis.fields,
        field_confidence=analysis.field_confidence,
        checks=result.checks,
        status=result.status,
        note="Pre-verificación: el archivo no se guardó. La decisión final es del personal técnico.",
    )


@router.post("/expedientes/{expediente_id}/rejap", response_model=ExpedienteDetail)
def check_rejap(expediente_id: int, db: Session = Depends(get_db), user: User = Depends(staff)):
    exp = _get_expediente(db, expediente_id, user)
    if exp.status == "validado":
        raise HTTPException(status_code=409, detail="El expediente ya fue validado y no admite cambios")
    ci_doc = next(
        (d for d in sorted(exp.documents, key=lambda d: d.uploaded_at, reverse=True)
         if d.doc_type == "cedula_identidad" and d.extracted_fields.get("numero_ci")),
        None,
    )
    if ci_doc is None:
        raise HTTPException(
            status_code=409,
            detail="Primero carga la cédula de identidad (se necesita su número para consultar el REJAP)",
        )
    ci = ci_doc.extracted_fields["numero_ci"]
    result = get_rejap_client().check(ci)
    exp.rejap_status = result.status
    exp.rejap_reference = result.reference
    exp.rejap_checked_at = result.checked_at
    if exp.audit_started_at is None:
        exp.audit_started_at = datetime.now(timezone.utc)
    recompute_status(exp, evaluate_expediente(exp.documents))
    db.commit()
    # Se registra la consulta sin guardar el número de cédula completo en el log.
    log_event(db, user, "REJAP_CONSULTADO", f"expediente={exp.id} resultado={result.status} ci=***{ci[-3:]}")
    db.refresh(exp)
    return _detail(exp, user)


@router.post("/expedientes/{expediente_id}/validate", response_model=ExpedienteDetail)
def validate_expediente(
    expediente_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.supervisor)),
):
    exp = _get_expediente(db, expediente_id, user)
    if exp.status != "auditado":
        raise HTTPException(
            status_code=409,
            detail="Solo se pueden validar expedientes con auditoría completa y REJAP sin antecedentes",
        )
    exp.status = "validado"
    exp.validated_by = user.username
    exp.validated_at = datetime.now(timezone.utc)
    db.commit()
    log_event(db, user, "EXPEDIENTE_VALIDADO", f"expediente={exp.id}")
    db.refresh(exp)
    return _detail(exp, user)
