"""Proveedor de verificación de identidad (IDV/KYC): lógica pura, sin base de datos ni HTTP.

Patrón puerto-adaptador (como `app/services/ocr.py`): el resto del sistema solo conoce
estados canónicos (`pending → in_review → approved | rejected`) y las reglas de
transición de aquí abajo. Hoy el proveedor es «local» (revisión humana); si mañana se
conecta uno externo, solo cambian la creación de la sesión y la normalización de su
respuesta, no los routers ni la base de datos.

El webhook de cualquier proveedor se valida igual:
- Firma HMAC-SHA256 del cuerpo crudo en la cabecera (aquí: `X-IDV-Signature: sha256=<hex>`).
- Idempotencia: reenvíos del mismo evento NO duplican ni corrompen el estado, y una
  decisión final nunca se degrada por un evento tardío o contradictorio.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import uuid

# Estados canónicos de la verificación.
PENDING, IN_REVIEW, APPROVED, REJECTED = "pending", "in_review", "approved", "rejected"
FINAL_STATUSES = (APPROVED, REJECTED)

# Estados que puede reportar un proveedor externo → estado canónico.
PROVIDER_STATUS_MAP: dict[str, str] = {
    "pending": PENDING, "created": PENDING, "not_started": PENDING, "awaiting_input": PENDING,
    "in_review": IN_REVIEW, "review": IN_REVIEW, "processing": IN_REVIEW,
    "under_review": IN_REVIEW, "screening": IN_REVIEW,
    "approved": APPROVED, "verified": APPROVED, "completed": APPROVED, "passed": APPROVED,
    "rejected": REJECTED, "declined": REJECTED, "failed": REJECTED,
}

# Transiciones permitidas: (estado actual, estado entrante) → estado final.
# None = no hay cambio (reenvío duplicado, evento tardío o contradicción: se ignora).
_TRANSITIONS: dict[str, dict[str, str | None]] = {
    PENDING: {PENDING: None, IN_REVIEW: IN_REVIEW, APPROVED: APPROVED, REJECTED: REJECTED},
    IN_REVIEW: {PENDING: None, IN_REVIEW: None, APPROVED: APPROVED, REJECTED: REJECTED},
    APPROVED: {PENDING: None, IN_REVIEW: None, APPROVED: None, REJECTED: None},
    REJECTED: {PENDING: None, IN_REVIEW: None, APPROVED: None, REJECTED: None},
}


def new_session_id() -> str:
    """Identificador único de sesión (se comparte con el proveedor y el webhook)."""
    return uuid.uuid4().hex


def normalize_status(raw: object) -> str | None:
    """Estado que reporta el proveedor → estado canónico. None si no se reconoce."""
    if not isinstance(raw, str):
        return None
    return PROVIDER_STATUS_MAP.get(raw.strip().lower())


def next_status(current: str, incoming: str) -> str | None:
    """Estado resultante de aplicar `incoming` sobre `current`; None = sin cambio.

    Reglas: los reenvíos duplicados no cambian nada, una decisión final
    (approved/rejected) nunca se revierte ni se degrada, y un evento «pending»
    no deshace una revisión ya iniciada.
    """
    return _TRANSITIONS.get(current, {}).get(incoming)


def webhook_signature(raw_body: bytes, secret: str) -> str:
    """Firma que el proveedor (o la prueba) debe enviar en la cabecera."""
    return "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()


def signature_valid(raw_body: bytes, secret: str, received: str | None) -> bool:
    """Compara en tiempo constante; acepta «sha256=<hex>» o el hex puro."""
    if not secret or not received:
        return False
    received = received.strip()
    if received.lower().startswith("sha256="):
        received = received[7:]
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.lower(), received.lower())


def parse_event(raw_body: bytes) -> dict:
    """JSON del webhook como diccionario; ValueError si no es un objeto válido."""
    data = json.loads(raw_body.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("el cuerpo del webhook debe ser un objeto JSON")
    return data