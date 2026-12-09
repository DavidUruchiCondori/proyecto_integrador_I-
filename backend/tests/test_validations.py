"""Validaciones de cuentas e ingreso: registro, correo único, login robusto y bloqueo."""
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.models import AuditLog, User
from app.db.session import SessionLocal
from app.main import app
from app.routers import auth as auth_router
from app.services import mailer, validators as val

BASE = {"full_name": "Familia Validada Uno", "username": "validada1", "email": "val.idada1@gmail.com",
        "city": "La Paz", "password": "Clave2026ok"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(mailer, "send_mail", lambda *a, **k: True)
    for d in (auth_router._register_attempts, auth_router._reset_attempts, auth_router._failures, auth_router._ip_failures):
        d.clear()


def reg(client, **over):
    return client.post("/api/auth/register", json={**BASE, **over})


# ------------------------------------------------------------------ funciones puras ----


@pytest.mark.parametrize("email,ok", [
    ("nombre@gmail.com", True), ("a.b-c_d+x@dominio.com.bo", True), ("sin-arroba.com", False), ("a@b", False),
    ("a..b@gmail.com", False), (".a@gmail.com", False), ("a.@gmail.com", False), ("a@-x.com", False),
    ("a@x.c", False), ("a b@gmail.com", False), ("a@@gmail.com", False), ("a" * 65 + "@gmail.com", False),
])
def test_email_format(email, ok):
    assert (val.email_problem(email) is None) is ok


def test_canonical_email_collapses_gmail_aliases():
    assert val.canonical_email("A.B+promo@GoogleMail.com") == val.canonical_email("ab@gmail.com")
    assert val.canonical_email("a.b@otro.com") != val.canonical_email("ab@otro.com")  # solo Gmail ignora puntos


@pytest.mark.parametrize("name,ok", [
    ("Familia Pérez-Gómez", True), ("Familia O'Brien", True), ("=1+1", False), ("<script>x</script>", False),
    ("123456", False), ("Ab", False),
])
def test_family_name(name, ok):
    assert (val.family_name_problem(val.clean_text(name)) is None) is ok


# ------------------------------------------------------------------------- registro ----


def test_register_normalizes_and_rejects_gmail_alias_duplicates(client):
    assert reg(client).status_code == 201
    # Misma casilla de Gmail escrita con otros puntos o con +etiqueta: debe contar como duplicada.
    assert reg(client, username="validada2", email="validada1@gmail.com").status_code == 409
    assert reg(client, username="validada3", email="v.a.l.i.d.a.d.a.1+otra@googlemail.com").status_code == 409


@pytest.mark.parametrize("over", [
    {"username": "admin"}, {"username": "Supervisor"}, {"username": "12345"},
    {"full_name": "   a    "}, {"full_name": "=cmd|' /C calc'!A0"}, {"city": "<b>x</b>"},
    {"password": "xxbadcase99"},  # contiene el usuario
    {"password": " Clave2026ok"}, {"password": "aaaaaaa1"},
])
def test_register_rejects_bad_data(client, over):
    base = {"username": "badcase", "email": "badcase@prueba.com"}
    r = reg(client, **{**base, **over})
    assert r.status_code == 422, r.text


def test_register_failures_are_logged(client):
    reg(client, username="admin", email="x1@prueba.com")
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="REGISTRO_RECHAZADO").count() >= 1


def test_register_has_no_repeat_email_field(client):
    # El correo se pide UNA vez: el servidor no exige (ni conoce) un segundo campo.
    r = reg(client, username="una_vez", email="una_vez@prueba.com")
    assert r.status_code == 201


# ---------------------------------------------------------------------------- login ----


def test_login_is_case_insensitive_for_username(client):
    assert client.post("/api/auth/login", data={"username": "TECNICO", "password": "demo1234"}).status_code == 200
    assert reg(client, username="MixtoCase", email="mixto@prueba.com").status_code == 201
    assert client.post("/api/auth/login", data={"username": "MIXTOCASE", "password": "Clave2026ok"}).status_code == 200


def test_lockout_counts_case_variants_together_and_reports_wait(client):
    for variant in ("tecnico", "Tecnico", "TECNICO", "tecnico", "tEcnico"):
        assert client.post("/api/auth/login", data={"username": variant, "password": "mala"}).status_code == 401
    blocked = client.post("/api/auth/login", data={"username": "tecnico", "password": "demo1234"})
    assert blocked.status_code == 429 and "Retry-After" in blocked.headers
    assert "minuto" in blocked.json()["detail"]
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="LOGIN_BLOQUEADO").count() >= 1


def test_lockout_threshold_is_configurable(client, monkeypatch):
    monkeypatch.setattr(settings, "login_max_failures", 3)
    for _ in range(3):
        client.post("/api/auth/login", data={"username": "supervisor", "password": "mala"})
    assert client.post("/api/auth/login", data={"username": "supervisor", "password": "demo1234"}).status_code == 429


def test_ip_lockout_stops_user_enumeration(client, monkeypatch):
    monkeypatch.setattr(settings, "login_ip_max_failures", 4)
    for i in range(4):
        client.post("/api/auth/login", data={"username": f"inexistente{i}", "password": "x"})
    assert client.post("/api/auth/login", data={"username": "otro_distinto", "password": "x"}).status_code == 429


def test_unknown_and_wrong_password_look_identical(client):
    a = client.post("/api/auth/login", data={"username": "no_existe", "password": "x"})
    b = client.post("/api/auth/login", data={"username": "tecnico", "password": "x"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_very_long_password_is_rejected_not_crashing(client):
    r = client.post("/api/auth/login", data={"username": "tecnico", "password": "x" * 5000})
    assert r.status_code == 401


def test_logout_is_logged(client):
    tok = client.post("/api/auth/login", data={"username": "auditor", "password": "demo1234"}).json()["access_token"]
    assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="LOGOUT", username="auditor").count() == 1


def test_forgot_password_accepts_username_in_any_case(client):
    assert client.post("/api/auth/forgot-password", json={"identifier": "TECNICO"}).status_code == 200
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="RECUPERACION_SOLICITADA", username="tecnico").count() >= 1
