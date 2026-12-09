"""Consulta filtrada de la bitácora (la usan el endpoint y los reportes, para que ambos vean lo mismo)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import Select, and_, not_, or_, select

from app.core.config import settings
from app.db.models import AuditLog
from app.services.logtext import ACTION_LABELS

LEVELS = ("info", "warn", "error")


def local_tz() -> timezone:
    return timezone(timedelta(hours=settings.report_utc_offset_hours))


def day_range(desde: date | None, hasta: date | None) -> tuple[datetime | None, datetime | None]:
    """Fechas locales (inclusive) → límites en UTC [inicio, fin)."""
    tz = local_tz()
    start = datetime.combine(desde, time.min, tzinfo=tz).astimezone(timezone.utc) if desde else None
    end = datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc) if hasta else None
    return start, end


_WARN_ACTIONS = ("DENEGADO", "FALLIDO", "BLOQUEADO", "RECHAZADO", "SIN_CUENTA")


def _error_cond():
    return and_(AuditLog.status_code.is_not(None), AuditLog.status_code >= 500)


def _warn_cond():
    return or_(
        and_(AuditLog.status_code.is_not(None), AuditLog.status_code >= 400, AuditLog.status_code < 500),
        *[AuditLog.action.like(f"%{w}%") for w in _WARN_ACTIONS],
    )


def severity(action: str, status_code: int | None) -> str:
    """error (5xx) | warn (4xx o evento de seguridad) | info."""
    if status_code is not None and status_code >= 500:
        return "error"
    if (status_code is not None and status_code >= 400) or any(w in action for w in _WARN_ACTIONS):
        return "warn"
    return "info"


def filtered(
    stmt: Select,
    *,
    q: str | None = None,
    usuario: str | None = None,
    accion: str | None = None,
    categoria: str | None = None,
    nivel: str | None = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> Select:
    start, end = day_range(desde, hasta)
    if start:
        stmt = stmt.where(AuditLog.created_at >= start)
    if end:
        stmt = stmt.where(AuditLog.created_at < end)
    if usuario:
        stmt = stmt.where(AuditLog.username == usuario.strip().lower())
    if accion:
        stmt = stmt.where(AuditLog.action == accion.strip().upper())
    if categoria in ("evento", "http"):
        stmt = stmt.where(AuditLog.category == categoria)
    if nivel == "error":
        stmt = stmt.where(_error_cond())
    elif nivel == "warn":
        stmt = stmt.where(_warn_cond(), not_(_error_cond()))
    elif nivel == "info":
        stmt = stmt.where(not_(or_(_error_cond(), _warn_cond())))
    if q:
        needle = q.strip()[:100]
        like = f"%{needle}%"
        # «sesión» también encuentra LOGIN/LOGOUT: se busca en la etiqueta en español de cada acción.
        by_label = [code for code, label in ACTION_LABELS.items() if needle.lower() in label.lower()]
        stmt = stmt.where(or_(
            AuditLog.username.ilike(like), AuditLog.action.ilike(like), AuditLog.detail.ilike(like),
            AuditLog.path.ilike(like), AuditLog.ip.ilike(like), AuditLog.action.in_(by_label),
        ))
    return stmt


def log_select() -> Select:
    return select(AuditLog)
