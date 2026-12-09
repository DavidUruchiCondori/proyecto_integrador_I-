"""Recuperación de contraseña: lógica pura (tokens, política, correo). No requiere FastAPI ni base de datos."""
import smtplib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.services import mailer
from app.services import password_reset as pr


def test_tokens_are_random_long_and_hashed():
    a, b = pr.generate_token(), pr.generate_token()
    assert a != b and len(a) >= 40
    assert pr.hash_token(a) == pr.hash_token(a) != pr.hash_token(b)
    assert a not in pr.hash_token(a) and len(pr.hash_token(a)) == 64


def test_expiry_is_in_the_future():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert pr.expiry(30, now) == now + timedelta(minutes=30)


@pytest.mark.parametrize("password,ok", [
    ("Segura2026", True), ("claveñ123", True), ("corta1", False), ("sololetras", False), ("12345678", False),
    ("demo1234", False), ("x" * 129 + "1", False), ("Ab3" * 24, True), ("Ab3" * 24 + "b", False),
    ("a1a1a1a1", False), ("Mario2026x", True),
])
def test_password_policy(password, ok):
    assert (pr.password_problems(password) == []) is ok


def test_password_cannot_equal_username_or_email():
    assert pr.password_problems("tecnico1", username="tecnico1")
    assert pr.password_problems("ana@demo1.com", email="ANA@demo1.com")


def test_mask_email_and_link():
    assert pr.mask_email("ana.perez@gmail.com") == "a***z@gmail.com"
    assert pr.mask_email("ab@x.org") == "a***@x.org"
    link = pr.reset_link("http://localhost:5173/", "TOK")
    assert link == "http://localhost:5173/#reset=TOK"  # fragmento: no viaja al servidor


def test_reset_email_contains_link_and_escapes_name():
    subject, text, html = mailer.reset_email("<b>Ana</b>", "http://x/#reset=TOK", 30)
    assert "http://x/#reset=TOK" in text and "30 minutos" in text
    assert "&lt;b&gt;Ana" in html and "<b>Ana</b>" not in html
    assert "Recupera" in subject


class _FakeSMTP:
    sent: list = []
    calls: list = []

    def __init__(self, host, port, timeout=None):
        _FakeSMTP.calls.append(("connect", host, port))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self):
        _FakeSMTP.calls.append(("starttls",))

    def login(self, user, password):
        _FakeSMTP.calls.append(("login", user, password))

    def send_message(self, msg):
        _FakeSMTP.sent.append(msg)


def _cfg(**over):
    base = dict(smtp_host="smtp.test", smtp_port=587, smtp_user="", smtp_password="", smtp_starttls=False,
                smtp_from="SEDEGES <no-responder@sedeges.local>")
    return SimpleNamespace(**{**base, **over})


def test_send_mail_uses_smtp_and_optional_tls_login(monkeypatch):
    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)
    _FakeSMTP.sent, _FakeSMTP.calls = [], []
    assert mailer.send_mail(_cfg(smtp_starttls=True, smtp_user="u", smtp_password="p"), "ana@x.org", "Hola", "texto", "<p>html</p>")
    assert [c[0] for c in _FakeSMTP.calls] == ["connect", "starttls", "login"]
    msg = _FakeSMTP.sent[0]
    assert msg["To"] == "ana@x.org" and msg["From"].startswith("SEDEGES") and msg.is_multipart()


def test_send_mail_without_smtp_host_only_logs(caplog):
    with caplog.at_level("WARNING", logger="sedeges.mailer"):
        assert mailer.send_mail(_cfg(smtp_host=""), "ana@x.org", "Asunto", "enlace-de-prueba") is False
    assert "enlace-de-prueba" in caplog.text


def test_send_mail_failure_does_not_raise(monkeypatch):
    def boom(*a, **k):
        raise ConnectionRefusedError("sin servidor")

    monkeypatch.setattr(smtplib, "SMTP", boom)
    assert mailer.send_mail(_cfg(), "ana@x.org", "Hola", "texto") is False
