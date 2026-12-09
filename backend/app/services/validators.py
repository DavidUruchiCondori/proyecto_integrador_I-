"""Validaciones de datos de entrada reutilizables (lógica pura: sin base de datos ni HTTP).

El servidor es quien decide: el frontend solo guía a la persona con los mismos criterios.
"""
from __future__ import annotations

import re

# Letras (con tildes y ñ), espacios, punto, apóstrofo y guion. Sin dígitos ni símbolos raros:
# evita nombres como «<script>», «=1+1» o solo números.
_NAME_RE = re.compile(r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ .'\-]*$")
_EMAIL_LOCAL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+$")
_EMAIL_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?$")

GMAIL_DOMAINS = ("gmail.com", "googlemail.com")

# Nombres de usuario que nadie puede registrar por su cuenta (suplantación del personal o del sistema).
RESERVED_USERNAMES = frozenset({
    "admin", "administrador", "administrator", "root", "superuser", "soporte", "support", "sistema",
    "system", "sedeges", "sedepos", "supervisor", "tecnico", "auditor", "anonimo", "anonymous",
    "api", "null", "undefined", "none", "me", "familia",
})


def clean_text(value: str) -> str:
    """Quita espacios sobrantes (inicio, fin y repetidos)."""
    return " ".join(value.split())


def family_name_problem(name: str) -> str | None:
    """`name` ya debe venir limpio con `clean_text`."""
    if len(name) < 3:
        return "El nombre de la familia debe tener al menos 3 letras."
    if len(name) > 120:
        return "El nombre de la familia no puede superar 120 caracteres."
    if not _NAME_RE.match(name) or sum(c.isalpha() for c in name) < 3:
        return "El nombre de la familia solo puede llevar letras, espacios, punto, apóstrofo y guion."
    return None


def city_problem(city: str) -> str | None:
    if len(city) < 2:
        return "Escribe la ciudad."
    if len(city) > 60:
        return "La ciudad no puede superar 60 caracteres."
    if not _NAME_RE.match(city):
        return "La ciudad solo puede llevar letras, espacios, punto, apóstrofo y guion."
    return None


def username_problem(username: str) -> str | None:
    """`username` ya viene en minúsculas. El formato básico lo valida el esquema (pydantic)."""
    if username in RESERVED_USERNAMES:
        return "Ese nombre de usuario está reservado. Elige otro."
    if not re.search(r"[a-z]", username):
        return "El usuario debe incluir al menos una letra."
    return None


def email_problem(email: str) -> str | None:
    """Formato de correo más estricto que una expresión simple (el correo real se confirma al recibir el mensaje)."""
    msg = "Escribe un correo válido, por ejemplo nombre@gmail.com."
    if len(email) > 254 or email.count("@") != 1:
        return msg
    local, domain = email.split("@")
    if not local or len(local) > 64 or not _EMAIL_LOCAL_RE.match(local):
        return msg
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return msg
    labels = domain.split(".")
    if len(labels) < 2 or any(not _EMAIL_LABEL_RE.match(lbl) or len(lbl) > 63 for lbl in labels):
        return msg
    if not re.fullmatch(r"[A-Za-z]{2,}", labels[-1]):
        return msg
    return None


def canonical_email(email: str) -> str:
    """Forma única de un correo para detectar duplicados.

    Gmail ignora los puntos y todo lo que va después de «+» (a.b+x@gmail.com == ab@gmail.com), así que
    sin esto una misma persona podría abrir varias cuentas con «el mismo» correo.
    """
    email = email.strip().lower()
    local, _, domain = email.partition("@")
    if domain in GMAIL_DOMAINS:
        local = local.split("+", 1)[0].replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


def email_domain_variants(email: str) -> tuple[str, ...]:
    """Dominios equivalentes al del correo (para buscar duplicados en la base)."""
    domain = email.strip().lower().rpartition("@")[2]
    return GMAIL_DOMAINS if domain in GMAIL_DOMAINS else (domain,)
