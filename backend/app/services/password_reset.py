"""Lógica pura de recuperación de contraseña (sin base de datos ni HTTP).

Diseño:
- Token aleatorio de 256 bits (`secrets.token_urlsafe`). En la base solo se guarda su SHA-256:
  si alguien lee la tabla no puede reconstruir enlaces válidos.
- Un solo uso y vencimiento corto.
- La respuesta de «olvidé mi contraseña» es idéntica exista o no la cuenta (no revela usuarios).
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

GENERIC_MESSAGE = (
    "Si la cuenta existe y tiene un correo registrado, te enviamos un enlace para crear una nueva contraseña. "
    "Revisa también la carpeta de spam."
)
MIN_LENGTH = 8
MAX_BYTES = 72  # límite de bcrypt: más largo se truncaría (o fallaría según la versión)
_COMMON = {
    "12345678", "123456789", "1234567890", "password", "password1", "contrasena", "contraseña",
    "qwertyui", "qwerty123", "abc12345", "demo1234", "admin123", "bolivia123", "adopcion123",
}


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def expiry(minutes: int, now: datetime | None = None) -> datetime:
    return (now or datetime.now(timezone.utc)) + timedelta(minutes=minutes)


def password_problems(password: str, username: str = "", email: str | None = None) -> list[str]:
    """Motivos por los que una contraseña nueva no se acepta (lista vacía = válida)."""
    problems: list[str] = []
    if len(password) < MIN_LENGTH:
        problems.append(f"Debe tener al menos {MIN_LENGTH} caracteres")
    if len(password.encode()) > MAX_BYTES:
        problems.append(f"No puede superar {MAX_BYTES} caracteres")
    if not re.search(r"[A-Za-zÁÉÍÓÚáéíóúÑñ]", password) or not re.search(r"\d", password):
        problems.append("Debe combinar letras y números")
    lowered = password.lower()
    if lowered in _COMMON:
        problems.append("Es una contraseña demasiado común")
    if username and lowered == username.lower():
        problems.append("No puede ser igual al usuario")
    elif username and len(username) >= 4 and username.lower() in lowered:
        problems.append("No puede contener tu nombre de usuario")
    if email and lowered == email.lower():
        problems.append("No puede ser igual al correo")
    elif email and len(email.partition("@")[0]) >= 4 and email.partition("@")[0].lower() in lowered:
        problems.append("No puede contener la primera parte de tu correo")
    if password != password.strip():
        problems.append("No puede empezar ni terminar con espacios")
    if len(set(lowered)) <= 2 and len(password) >= MIN_LENGTH:
        problems.append("Es demasiado repetitiva")
    return problems


def mask_email(email: str) -> str:
    """ana.perez@gmail.com -> a***z@gmail.com (para registros, nunca para la respuesta pública)."""
    local, _, domain = email.partition("@")
    if len(local) <= 2:
        return f"{local[:1]}***@{domain}"
    return f"{local[0]}***{local[-1]}@{domain}"


def reset_link(frontend_url: str, token: str) -> str:
    # El token va en el fragmento (#) para que el navegador no lo envíe al servidor ni a otros sitios.
    return f"{frontend_url.rstrip('/')}/#reset={token}"
