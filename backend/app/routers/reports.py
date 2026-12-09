"""Reportes descargables (Excel y PDF).

Permisos (mínimo privilegio):
- Reportes operativos (expedientes, documentos, familias, niños, vinculaciones, intereses, eficiencia):
  personal técnico, supervisor y auditor.
- Reportes sensibles (usuarios y bitácora): SOLO el rol más alto (LOG_ROLES).
- La familia no descarga reportes.
Toda exportación queda en la bitácora (quién, qué sección, formato, filas, período).
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.period import period_params
from app.core.security import INTERNAL_ROLES, LOG_ROLES, log_event, require_roles
from app.db.models import Expediente, User
from app.db.session import get_db
from app.services import reports as rp

router = APIRouter(prefix="/api/reports", tags=["reportes"])

internal = require_roles(*INTERNAL_ROLES)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PDF = "application/pdf"


def _is_top(user: User) -> bool:
    return user.role in LOG_ROLES


def _allowed_sections(user: User) -> list[str]:
    return [k for k, (_b, restricted, _p) in rp.SECTIONS.items() if _is_top(user) or not restricted]


def _meta(title: str, user: User, ctx: rp.Ctx, filters: str = "") -> rp.Meta:
    return rp.Meta(
        title=title, generated_by=f"{user.full_name} ({rp.ROLE_LABEL.get(user.role.value, user.role.value)})",
        generated_at=rp.now_local(), period=ctx.period_label, filters=filters,
    )


def _file(data: bytes, kind: str, name: str, fmt: str) -> Response:
    stamp = rp.now_local().strftime("%Y%m%d_%H%M")
    return Response(
        content=data, media_type=XLSX if fmt == "xlsx" else PDF,
        headers={
            "Content-Disposition": f'attachment; filename="{name}_{stamp}.{fmt}"',
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        },
    )


def _render(tables: list[rp.Table], meta: rp.Meta, fmt: str) -> bytes:
    return rp.to_xlsx(tables, meta) if fmt == "xlsx" else rp.to_pdf(tables, meta)


@router.get("")
def catalog(user: User = Depends(internal)):
    """Qué reportes puede descargar quien consulta (la pantalla de «Reportes» se arma con esto)."""
    return [
        {"key": k, "title": rp.SECTION_TITLES[k], "supports_period": rp.SECTIONS[k][2], "restricted": rp.SECTIONS[k][1]}
        for k in _allowed_sections(user)
    ]


@router.get("/general")
def general_report(
    formato: str = Query("pdf", pattern="^(xlsx|pdf)$"),
    period: tuple[date | None, date | None] = Depends(period_params),
    db: Session = Depends(get_db),
    user: User = Depends(internal),
):
    """Reporte institucional consolidado (sirve como reporte mensual si se elige el rango del mes)."""
    desde, hasta = period
    ctx = rp.Ctx(desde=desde, hasta=hasta, max_rows=settings.report_max_rows_xlsx if formato == "xlsx" else settings.report_max_rows_pdf)
    keys = list(rp.GENERAL_PUBLIC) + (list(rp.GENERAL_RESTRICTED) if _is_top(user) else [])
    if formato == "pdf" and "bitacora" in keys:
        ctx.max_rows = 300  # en PDF la bitácora va resumida; el detalle completo está en el Excel
    tables = [rp.SECTIONS[k][0](db, ctx) for k in keys]
    data = _render(tables, _meta("Reporte general del sistema", user, ctx), formato)
    log_event(db, user, "REPORTE_EXPORTADO", f"seccion=general formato={formato} hojas={len(tables)} periodo={ctx.period_label}")
    return _file(data, "general", "reporte_general", formato)


@router.get("/expedientes/{expediente_id}/pdf")
def expediente_detail_pdf(
    expediente_id: int, db: Session = Depends(get_db), user: User = Depends(internal),
):
    """PDF detallado de UN expediente (familia, cronología, requisitos, documentos, REJAP y trazabilidad)."""
    exp = db.get(Expediente, expediente_id)
    if exp is None:
        raise HTTPException(status_code=404, detail="Expediente no encontrado")
    ctx = rp.Ctx()
    meta = _meta(f"Ficha detallada del expediente {exp.family.code}", user, ctx)
    data = rp.expediente_pdf(db, exp, meta, include_trace=_is_top(user))
    log_event(db, user, "REPORTE_EXPORTADO", f"seccion=expediente expediente={exp.id} formato=pdf")
    return _file(data, "expediente", f"expediente_{exp.family.code}", "pdf")


@router.get("/{section}")
def section_report(
    section: str,
    formato: str = Query("xlsx", pattern="^(xlsx|pdf)$"),
    period: tuple[date | None, date | None] = Depends(period_params),
    # Filtros extra, usados por la bitácora (los demás reportes los ignoran).
    q: str | None = Query(None, max_length=100),
    usuario: str | None = Query(None, max_length=50),
    accion: str | None = Query(None, max_length=60),
    categoria: str | None = Query(None, pattern="^(evento|http)$"),
    nivel: str | None = Query(None, pattern="^(info|warn|error)$"),
    db: Session = Depends(get_db),
    user: User = Depends(internal),
):
    entry = rp.SECTIONS.get(section)
    if entry is None:
        raise HTTPException(status_code=404, detail="Ese reporte no existe")
    builder, restricted, supports_period = entry
    if restricted and not _is_top(user):
        log_event(db, user, "ACCESO_DENEGADO", f"reporte={section}")
        raise HTTPException(status_code=403, detail="Tu rol no tiene permiso para este reporte")
    # Las fechas ya vienen validadas (formato, no futuras, orden). Los apartados sin fecha las ignoran.
    desde, hasta = period if supports_period else (None, None)
    log_filters = {"q": q, "usuario": usuario, "accion": accion, "categoria": categoria, "nivel": nivel}
    ctx = rp.Ctx(
        desde=desde, hasta=hasta, log_filters={k: v for k, v in log_filters.items() if v},
        max_rows=settings.report_max_rows_xlsx if formato == "xlsx" else settings.report_max_rows_pdf,
    )
    table = builder(db, ctx)
    filt = ", ".join(f"{k}={v}" for k, v in ctx.log_filters.items()) if section == "bitacora" else ""
    data = _render([table], _meta(f"Reporte de {table.title.lower()}", user, ctx, filt), formato)
    log_event(db, user, "REPORTE_EXPORTADO",
              f"seccion={section} formato={formato} filas={len(table.rows)} periodo={ctx.period_label} {filt}".strip()[:500])
    return _file(data, section, f"reporte_{section}", formato)
