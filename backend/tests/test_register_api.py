"""Registro público de familias con correo real (API)."""
import pytest
from fastapi.testclient import TestClient

from app.db.models import Family, User
from app.db.session import SessionLocal
from app.main import app
from app.routers import auth as auth_router
from app.services import mailer

NEW = {
    "full_name": "Familia Prueba Registro",
    "username": "Registro1",
    "email": "Registro1@Prueba.com",
    "city": "La Paz",
    "password": "Clave2026ok",
}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    box: list = []
    monkeypatch.setattr(mailer, "send_mail", lambda cfg, to, subject, text, html=None: box.append((to, subject, text)) or True)
    auth_router._register_attempts.clear()
    auth_router._reset_attempts.clear()
    return box


def register(client, **over):
    return client.post("/api/auth/register", json={**NEW, **over})


def test_register_creates_family_account_and_sends_welcome(client, outbox):
    r = register(client)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["role"] == "familia" and body["user"]["family_id"] is not None
    assert body["user"]["username"] == "registro1"
    assert outbox and outbox[-1][0] == "registro1@prueba.com"  # correo normalizado a minúsculas
    with SessionLocal() as db:
        u = db.query(User).filter_by(username="registro1").one()
        fam = db.get(Family, u.family_id)
        assert fam.display_name == NEW["full_name"] and fam.code.startswith("FAM-")
    # La sesión queda iniciada: el token sirve.
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200


def test_new_account_can_login_and_recover_password(client, outbox):
    assert client.post("/api/auth/login", data={"username": "registro1", "password": NEW["password"]}).status_code == 200
    assert client.post("/api/auth/forgot-password", json={"identifier": "registro1@prueba.com"}).status_code == 200
    assert outbox[-1][0] == "registro1@prueba.com" and "#reset=" in outbox[-1][2]


def test_duplicates_are_rejected(client):
    assert register(client).status_code == 409  # mismo usuario
    assert register(client, username="otro_usuario").status_code == 409  # mismo correo
    assert register(client, username="REGISTRO1", email="otro@prueba.com").status_code == 409  # usuario sin importar mayúsculas


@pytest.mark.parametrize("over", [
    {"email": "no-es-correo"},
    {"email": "a@b"},
    {"password": "corta1"},
    {"password": "sololetrasaqui"},
    {"password": "demo1234"},
    {"username": "con espacios"},
    {"city": ""},
])
def test_invalid_data_is_rejected(client, over):
    base = {"username": "valido_x", "email": "valido_x@prueba.com"}
    assert register(client, **{**base, **over}).status_code == 422


def test_cannot_pick_a_staff_role(client):
    r = register(client, username="intruso", email="intruso@prueba.com", role="supervisor")
    assert r.status_code == 201 and r.json()["user"]["role"] == "familia"  # el campo extra se ignora


def test_registration_is_rate_limited(client):
    for i in range(auth_router.REGISTER_MAX_REQUESTS):
        register(client, username=f"limite{i}", email=f"limite{i}@prueba.com")
    assert register(client, username="limite_x", email="limite_x@prueba.com").status_code == 429
