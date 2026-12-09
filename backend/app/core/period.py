"""Validación única de rangos de fechas (desde / hasta) para reportes y bitácora.

Reglas (el servidor decide; el frontend solo guía):
- Formato AAAA-MM-DD y fecha real del calendario (no existe el 31 de noviembre).
- No puede ser futura: se mide con el día de hoy en Bolivia (UTC-4), no en UTC.
- «desde» no puede ser posterior a «hasta».
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone

from fastapi import HTTPException, Query

from app.services.auditlog import local_tz

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MIN_YEAR = 2000


def today_local() -> date:
    return datetime.now(timezone.utc).astimezone(local_tz()).date()


def _fmt(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _parse(label: str, raw: str | None) -> date | None:
    if raw is None or not raw.strip():
        return None
    raw = raw.strip()
    if not _ISO.match(raw):
        raise HTTPException(422, f"La fecha «{label}» no es válida. Usa el formato AAAA-MM-DD, por ejemplo 2026-11-14.")
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise HTTPException(422, f"La fecha «{label}» ({raw}) no existe en el calendario.") from None


def validate_period(desde: str | None, hasta: str | None) -> tuple[date | None, date | None]:
    d, h = _parse("desde", desde), _parse("hasta", hasta)
    today = today_local()
    for label, v in (("desde", d), ("hasta", h)):
        if v is None:
            continue
        if v.year < MIN_YEAR:
            raise HTTPException(422, f"La fecha «{label}» ({_fmt(v)}) es demasiado antigua.")
        if v > today:
            raise HTTPException(
                422, f"La fecha «{label}» ({_fmt(v)}) todavía no ha llegado: no se puede pedir información de días futuros (hoy es {_fmt(today)})."
            )
    if d and h and d > h:
        raise HTTPException(422, f"La fecha «desde» ({_fmt(d)}) no puede ser posterior a «hasta» ({_fmt(h)}).")
    return d, h


def period_params(
    desde: str | None = Query(None, max_length=10, description="AAAA-MM-DD (hora de Bolivia), inclusive"),
    hasta: str | None = Query(None, max_length=10, description="AAAA-MM-DD (hora de Bolivia), inclusive"),
) -> tuple[date | None, date | None]:
    """Dependencia de FastAPI: devuelve (desde, hasta) ya validadas o responde 422 en español."""
    return validate_period(desde, hasta)
