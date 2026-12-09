"""Verificación de identidad (IDV/KYC) a través de la API.

Cubre: permisos, creación de sesión con capturas, rechazo de archivos que no son
imágenes, conflicto de sesión activa, webhook firmado (idempotencia y eventos
contradictorios), decisión del supervisor y reintento tras un rechazo.

Cada prueba usa una cuenta distinta (o en el estado correcto) porque los estados
persisten en la misma base de pruebas durante todo el módulo.
"""
import hashlib
import hmac as hmac_mod
import io
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

WEBHOOK_SECRET = "secreto-de-prueba-idv"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def jpg(color=(200, 60, 60)) -> bytes:
    """JPEG mínimo y válido (el endpoint valida la firma real, no el nombre)."""
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, format="JPEG")
    return buf.getvalue()


def login(client, username):
    r = client.post("/api/auth/login", data={"username": username, "password": "demo1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


RUN_TAG = uuid.uuid4().hex[:8]  # usuarios únicos por corrida (la base de pruebas puede persistir)

# El nombre válido solo admite letras/espacios/punto/apóstrofo/guion: los números van en palabras.
NUM_WORD = {1: "Uno", 2: "Dos", 3: "Tres", 4: "Cuatro", 5: "Cinco",
            6: "Seis", 7: "Siete", 8: "Ocho", 9: "Nueve", 10: "Diez"}


def register_familia(client, n: int) -> dict[str, str]:
    """Cuenta de familia nueva (los sembrados se agotan entre pruebas)."""
    username = f"idvflow{RUN_TAG}{n}"
    r = client.post("/api/auth/register", json={
        "full_name": f"Familia Prueba IDV {NUM_WORD[n]}", "username": username,
        "email": f"{username}@prueba.local", "city": "La Paz", "password": "Verificacion2026",
    })
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def start_session(client, headers, anverso=None, reverso=None, selfie=None, signals="{}"):
    files = {
        "anverso": ("anverso.jpg", anverso if anverso is not None else jpg((10, 10, 10)), "image/jpeg"),
        "reverso": ("reverso.jpg", reverso if reverso is not None else jpg((20, 20, 20)), "image/jpeg"),
        "selfie": ("selfie.jpg", selfie if selfie is not None else jpg((30, 30, 30)), "image/jpeg"),
    }
    return client.post("/api/idv/sessions", files=files, data={"liveness_signals": signals}, headers=headers)


def signed(body: dict, secret: str = WEBHOOK_SECRET):
    raw = json.dumps(body).encode()
    sig = "sha256=" + hmac_mod.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return raw, {"X-IDV-Signature": sig}


def post_webhook(client, body: dict, secret: str = WEBHOOK_SECRET):
    raw, headers = signed(body, secret)
    return client.post("/api/idv/webhook", content=raw, headers=headers)


def test_idv_requires_authentication(client):
    assert client.post("/api/idv/sessions").status_code == 401
    assert client.get("/api/idv/status").status_code == 401
    assert client.get("/api/idv/sessions").status_code == 401


def test_start_session_puts_user_in_review(client):
    fam = login(client, "familia1")
    assert client.get("/api/idv/status", headers=fam).json()["idv_status"] == "pending"

    r = start_session(client, fam, signals='{"blink": "true", "turn": "true"}')
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "in_review" and body["idv_status"] == "in_review" and body["session_id"]

    status = client.get("/api/idv/status", headers=fam).json()
    assert status["idv_status"] == "in_review" and status["session_id"] == body["session_id"]


def test_second_session_while_in_review_conflicts(client):
    fam = login(client, "familia1")  # quedó in_review en la prueba anterior
    assert start_session(client, fam).status_code == 409


def test_rejects_non_image_files(client):
    fam = login(client, "familia2")
    r = start_session(client, fam, anverso=b"no es una imagen")
    assert r.status_code == 415
    # La sesión no se creó: el usuario sigue «pending» y puede reintentar.
    assert client.get("/api/idv/status", headers=fam).json()["idv_status"] == "pending"


def test_rejects_oversized_image(client):
    fam = login(client, "familia2")  # sigue pending: el conflicto no se dispara antes
    big = jpg() + b"\x00" * (settings.idv_max_image_mb * 1024 * 1024 + 1)
    assert start_session(client, fam, anverso=big).status_code == 413
    assert client.get("/api/idv/status", headers=fam).json()["idv_status"] == "pending"


def test_supervisor_panel_and_decision_flow(client):
    fam, sup, tec = register_familia(client, 4), login(client, "supervisor"), login(client, "tecnico")
    fam_username = f"idvflow{RUN_TAG}4"
    sid = start_session(client, fam, signals='{"blink": "true"}').json()["session_id"]

    # El listado es para personal interno; la familia no ve las sesiones de nadie.
    assert client.get("/api/idv/sessions", headers=tec).status_code == 200
    assert client.get("/api/idv/sessions", headers=fam).status_code == 403
    rows = client.get("/api/idv/sessions", headers=sup).json()
    row = next(s for s in rows if s["session_id"] == sid)
    assert row["username"] == fam_username and row["status"] == "in_review"
    assert {a["kind"] for a in row["artifacts"]} == {"anverso", "reverso", "selfie"}
    assert row["liveness"] == {"blink": "true"}
    assert row["decided_at"] is None  # todavía sin decisión

    # El técnico consulta pero NO decide; el supervisor sí.
    assert client.post(
        f"/api/idv/sessions/{sid}/decision",
        json={"decision": "approved"},
        headers=tec,
    ).status_code == 403
    r = client.post(
        f"/api/idv/sessions/{sid}/decision",
        json={"decision": "approved", "reason": "Coincide con el titular"},
        headers=sup,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"

    # El usuario queda verificado y la sesión ya no admite otra decisión.
    assert client.get("/api/idv/status", headers=fam).json()["idv_status"] == "approved"
    assert client.post(
        f"/api/idv/sessions/{sid}/decision",
        json={"decision": "rejected", "reason": "intento duplicado"},
        headers=sup,
    ).status_code == 409


def test_artifact_image_is_served_to_internal_only(client):
    fam, sup = login(client, "familia2"), login(client, "supervisor")
    sid = start_session(client, fam).json()["session_id"]

    r = client.get(f"/api/idv/sessions/{sid}/artifacts/anverso", headers=sup)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"

    # La evidencia es solo para personal interno; piezas desconocidas → 404.
    assert client.get(f"/api/idv/sessions/{sid}/artifacts/anverso", headers=fam).status_code == 403
    assert client.get(f"/api/idv/sessions/{sid}/artifacts/dorso", headers=sup).status_code == 404
    assert client.get("/api/idv/sessions/no-existe/artifacts/selfie", headers=sup).status_code == 404


def test_webhook_not_configured_rejects(client, monkeypatch):
    monkeypatch.setattr(settings, "idv_webhook_secret", "")
    assert client.post("/api/idv/webhook", content=b"{}").status_code == 503


def test_webhook_full_flow_with_signature(client, monkeypatch):
    monkeypatch.setattr(settings, "idv_webhook_secret", WEBHOOK_SECRET)
    fam = register_familia(client, 1)
    sid = start_session(client, fam).json()["session_id"]

    # Sin firma o con firma incorrecta: rechazado (y queda en la bitácora como sospecha).
    assert client.post("/api/idv/webhook", content=b"{}").status_code == 401
    raw_bad, headers_bad = signed({"session_id": sid, "status": "approved"}, secret="secreto-incorrecto")
    assert client.post("/api/idv/webhook", content=raw_bad, headers=headers_bad).status_code == 401

    # Decisión firmada: se aplica y el usuario queda verificado.
    r = post_webhook(client, {"session_id": sid, "status": "approved", "reason": "ok"})
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "status": "approved", "deduplicated": False}
    assert client.get("/api/idv/status", headers=fam).json()["idv_status"] == "approved"

    # Idempotencia: reenvío del mismo evento y contradicción no cambian la decisión final.
    assert post_webhook(client, {"session_id": sid, "status": "approved"}).json()["deduplicated"] is True
    assert post_webhook(client, {"session_id": sid, "status": "rejected"}).json()["deduplicated"] is True
    assert client.get("/api/idv/status", headers=fam).json()["idv_status"] == "approved"

    # Estado no reconocido y sesión inexistente.
    assert post_webhook(client, {"session_id": sid, "status": "explosion"}).status_code == 422
    assert post_webhook(client, {"session_id": "no-existe", "status": "approved"}).status_code == 404


def test_retry_allowed_after_rejection(client, monkeypatch):
    monkeypatch.setattr(settings, "idv_webhook_secret", WEBHOOK_SECRET)
    fam = register_familia(client, 2)
    sid1 = start_session(client, fam).json()["session_id"]
    r = post_webhook(client, {"session_id": sid1, "status": "rejected", "reason": "captura ilegible"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert client.get("/api/idv/status", headers=fam).json()["idv_status"] == "rejected"

    # Tras un rechazo la persona puede repetir: sesión nueva y de vuelta a «in_review».
    r2 = start_session(client, fam)
    assert r2.status_code == 201, r2.text
    assert r2.json()["session_id"] != sid1
    status = client.get("/api/idv/status", headers=fam).json()
    assert status["idv_status"] == "in_review" and status["session_id"] == r2.json()["session_id"]


def test_idv_actions_are_audited(client, monkeypatch):
    monkeypatch.setattr(settings, "idv_webhook_secret", WEBHOOK_SECRET)
    fam = register_familia(client, 3)
    sid = start_session(client, fam, signals='{"blink": "true"}').json()["session_id"]
    post_webhook(client, {"session_id": sid, "status": "rejected", "reason": "prueba de vida poco clara"})

    from sqlalchemy import select

    from app.db.models import AuditLog
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        rows = list(db.scalars(select(AuditLog).where(AuditLog.action.like("IDV_%"))))
    actions = {row.action for row in rows}
    assert {"IDV_SESION_INICIADA", "IDV_WEBHOOK_PROCESADO"} <= actions
    # Fila de ESTA sesión: la base de pruebas conserva corridas anteriores, no se toma la primera.
    started = next(
        row for row in rows
        if row.action == "IDV_SESION_INICIADA" and row.detail.startswith(f"sesion={sid[:12]}")
    )
    # En la bitácora solo metadatos: recorte del id y conteo, jamás las imágenes.
    assert "imagenes=3" in started.detail and "selfie" not in started.detail