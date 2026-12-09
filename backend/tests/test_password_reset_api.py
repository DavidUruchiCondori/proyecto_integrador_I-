"""Recuperación de contraseña a través de la API (requiere FastAPI + base de datos de pruebas)."""
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.security import hash_password
from app.db.models import PasswordReset, Role, User
from app.db.session import SessionLocal
from app.main import app
from app.routers import auth as auth_router
from app.services import mailer
from app.services import password_reset as pr

USER, EMAIL, OLD = "recuperar", "recuperar@prueba.local", "Inicial2026"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            db.add(User(username=USER, full_name="Cuenta de Prueba", role=Role.auditor, email=EMAIL,
                        password_hash=hash_password(OLD)))
            db.commit()
        yield c


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    """Captura los correos en vez de enviarlos y reinicia el límite de solicitudes."""
    box: list = []
    monkeypatch.setattr(mailer, "send_mail", lambda cfg, to, subject, text, html=None: box.append((to, text)) or True)
    auth_router._reset_attempts.clear()
    return box


def token_from(box) -> str:
    return re.search(r"#reset=([\w-]+)", box[-1][1]).group(1)


def forgot(client, who):
    return client.post("/api/auth/forgot-password", json={"identifier": who})


def reset(client, token, password):
    return client.post("/api/auth/reset-password", json={"token": token, "new_password": password})


def login(client, password):
    return client.post("/api/auth/login", data={"username": USER, "password": password})


def test_full_recovery_flow(client, outbox):
    r = forgot(client, USER)
    assert r.status_code == 200 and r.json()["message"] == pr.GENERIC_MESSAGE
    assert outbox and outbox[-1][0] == EMAIL
    token = token_from(outbox)

    assert reset(client, token, "NuevaClave2026").status_code == 200
    assert login(client, "NuevaClave2026").status_code == 200
    assert login(client, OLD).status_code == 401
    assert reset(client, token, "OtraClave2026").status_code == 400  # un solo uso


def test_login_by_email_identifier_also_works(client, outbox):
    assert forgot(client, EMAIL.upper()).status_code == 200
    assert outbox and outbox[-1][0] == EMAIL


def test_unknown_account_gets_identical_response_and_no_mail(client, outbox):
    known, unknown = forgot(client, USER), forgot(client, "no_existe_nadie")
    assert unknown.status_code == known.status_code == 200
    assert unknown.json() == known.json()
    assert len(outbox) == 1  # solo la cuenta real recibió correo


def test_weak_password_is_rejected_without_consuming_token(client, outbox):
    forgot(client, USER)
    token = token_from(outbox)
    weak = reset(client, token, "12345678")
    assert weak.status_code == 422 and "común" in weak.json()["detail"]
    assert reset(client, token, "ClaveFuerte2027").status_code == 200  # el token seguía vigente


def test_expired_and_unknown_tokens_are_rejected(client, outbox):
    forgot(client, USER)
    token = token_from(outbox)
    with SessionLocal() as db:
        rec = db.query(PasswordReset).filter_by(token_hash=pr.hash_token(token)).one()
        rec.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert reset(client, token, "ClaveFuerte2028").status_code == 400
    assert reset(client, "x" * 43, "ClaveFuerte2028").status_code == 400


def test_new_request_invalidates_previous_link(client, outbox):
    forgot(client, USER)
    first = token_from(outbox)
    forgot(client, USER)
    second = token_from(outbox)
    assert first != second
    assert reset(client, first, "ClaveFuerte2029").status_code == 400
    assert reset(client, second, "ClaveFuerte2029").status_code == 200


def test_token_is_not_stored_in_clear(client, outbox):
    forgot(client, USER)
    token = token_from(outbox)
    with SessionLocal() as db:
        hashes = [r.token_hash for r in db.query(PasswordReset).all()]
    assert token not in hashes and pr.hash_token(token) in hashes


def test_requests_are_rate_limited(client, outbox):
    codes = [forgot(client, USER).status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and codes[5] == 429


def test_recovery_events_are_audited_and_clear_lockout(client, outbox):
    for _ in range(5):
        login(client, "mala-clave")
    assert login(client, "mala-clave").status_code == 429  # bloqueada por intentos fallidos
    forgot(client, USER)
    assert reset(client, token_from(outbox), "ClaveFinal2030").status_code == 200
    assert login(client, "ClaveFinal2030").status_code == 200  # el bloqueo se levantó
    sup = client.post("/api/auth/login", data={"username": "supervisor", "password": "demo1234"}).json()["access_token"]
    log = client.get("/api/audit-log?limit=500", headers={"Authorization": f"Bearer {sup}"}).json()
    actions = {e["action"] for e in log}
    assert {"RECUPERACION_SOLICITADA", "RECUPERACION_COMPLETADA"} <= actions
