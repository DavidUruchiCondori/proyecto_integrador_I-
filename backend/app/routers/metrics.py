from collections import Counter
from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.period import period_params
from app.core.security import INTERNAL_ROLES, LOG_ROLES, log_event, require_roles
from app.db.models import AuditLog, User
from app.db.session import get_db
from app.schemas import AuditLogOut
from app.services.auditlog import filtered, severity
from app.services.logtext import action_label
from app.services.metrics import compute_metrics

router = APIRouter(prefix="/api", tags=["metricas"])


@router.get("/metrics")
def metrics(db: Session = Depends(get_db), _: User = Depends(require_roles(*INTERNAL_ROLES))):
    return compute_metrics(db)


def _filters(
    q: str | None = Query(None, max_length=100, description="Texto libre: usuario, acción, detalle, ruta o IP"),
    usuario: str | None = Query(None, max_length=50),
    accion: str | None = Query(None, max_length=60),
    categoria: str | None = Query(None, pattern="^(evento|http)$"),
    nivel: str | None = Query(None, pattern="^(info|warn|error)$"),
    period: tuple[date | None, date | None] = Depends(period_params),  # valida formato, futuro y orden → 422
) -> dict:
    return {"q": q, "usuario": usuario, "accion": accion, "categoria": categoria,
            "nivel": nivel, "desde": period[0], "hasta": period[1]}


@router.get("/audit-log", response_model=list[AuditLogOut])
def audit_log(
    response: Response,
    limit: int = Query(100, ge=1, le=500),
    antes_de: int | None = Query(None, ge=1, description="Cursor: devuelve solo filas con id menor a este (paginación estable)"),
    f: dict = Depends(_filters),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*LOG_ROLES)),
):
    """Bitácora completa. SOLO el rol más alto (supervisor): contiene IPs, rutas y actividad de todo el personal."""
    # Primero se deja constancia de la consulta y después se lee: así el total y la lista coinciden.
    log_event(db, user, "BITACORA_CONSULTADA", f"filtros={ {k: v for k, v in f.items() if v} } antes_de={antes_de}"[:500])
    base = filtered(select(AuditLog), **f)
    response.headers["X-Total-Count"] = str(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    page = base.where(AuditLog.id < antes_de) if antes_de else base
    return list(db.scalars(page.order_by(AuditLog.id.desc()).limit(limit)))


@router.get("/audit-log/resumen")
def audit_log_summary(
    f: dict = Depends(_filters),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*LOG_ROLES)),
):
    """Conteos para las tarjetas de la pantalla de bitácora (con los mismos filtros)."""
    rows = list(db.execute(filtered(select(AuditLog.action, AuditLog.username, AuditLog.status_code), **f)))
    levels = Counter(severity(a, sc) for a, _u, sc in rows)
    return {
        "total": len(rows),
        "por_nivel": {k: levels.get(k, 0) for k in ("info", "warn", "error")},
        "top_acciones": Counter(a for a, _u, _s in rows).most_common(8),
        "top_usuarios": Counter(u for _a, u, _s in rows).most_common(8),
        # Código para filtrar + etiqueta en español para mostrar.
        "acciones": [{"codigo": a, "etiqueta": action_label(a)} for a in sorted({a for a, _u, _s in rows})],
        "usuarios": sorted({u for _a, u, _s in rows}),
    }
