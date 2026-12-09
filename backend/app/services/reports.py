"""Reportes en Excel (.xlsx) y PDF.

Estructura:
- Los *constructores* (`build_*`) consultan la base y devuelven una `Table` neutra (columnas, filas, resumen).
- Los *escritores* (`to_xlsx`, `to_pdf`) convierten cualquier `Table` al formato pedido.
Así cada sección tiene Excel y PDF sin duplicar lógica, y agregar una sección nueva es agregar un constructor.

Privacidad: nunca salen contraseñas, tokens, texto OCR completo ni números de cédula completos.
Seguridad: las celdas de Excel que empiezan con = + - @ se guardan como TEXTO (evita inyección de fórmulas).
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable
from xml.sax.saxutils import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import (
    AuditLog, Child, Document, Expediente, Family, InterestExpression, MatchDecision, User,
)
from app.services import logtext
from app.services.auditlog import day_range, filtered, local_tz, severity
from app.services.metrics import compute_metrics
from app.services.password_reset import mask_email
from app.services.requirements import REQUIREMENT_BY_KEY, evaluate_expediente, summarize

INSTITUTION = "SEDEGES · Plataforma de Adopciones (prototipo, datos sintéticos)"

STATUS_LABEL = {
    "en_auditoria": "En auditoría", "auditado": "Auditado", "validado": "Validado", "observado": "Observado",
}
REJAP_LABEL = {
    "pendiente": "Pendiente", "sin_antecedentes": "Sin antecedentes",
    "con_antecedentes": "Con antecedentes", "no_disponible": "Servicio no disponible",
}
REQ_STATUS_LABEL = {"cumple": "Cumple", "revisar": "Revisar", "falta": "Falta"}
ROLE_LABEL = {"tecnico": "Personal técnico", "supervisor": "Supervisor", "auditor": "Auditor", "familia": "Familia"}
OPENNESS = {0: "Ninguna", 1: "Leve", 2: "Amplia"}
LEVEL_LABEL = {"info": "Info", "warn": "Alerta", "error": "Error"}


# ------------------------------------------------------------------ modelo ----


@dataclass
class Table:
    key: str
    title: str
    columns: list[str]
    rows: list[list[Any]]
    summary: list[tuple[str, Any]] = field(default_factory=list)
    sheet: str = ""  # nombre de hoja (máx. 31 caracteres)
    note: str = ""
    truncated: bool = False
    pdf_hide: tuple[str, ...] = ()  # columnas que solo van en Excel (en PDF no caben sin partir palabras)


@dataclass
class Meta:
    title: str
    generated_by: str
    generated_at: datetime  # hora local
    period: str = "Todo el historial"
    filters: str = ""


@dataclass
class Ctx:
    desde: date | None = None
    hasta: date | None = None
    max_rows: int = 50_000
    log_filters: dict = field(default_factory=dict)

    @property
    def period_label(self) -> str:
        if self.desde and self.hasta:
            return f"{self.desde:%d/%m/%Y} al {self.hasta:%d/%m/%Y}"
        if self.desde:
            return f"Desde el {self.desde:%d/%m/%Y}"
        if self.hasta:
            return f"Hasta el {self.hasta:%d/%m/%Y}"
        return "Todo el historial"


def local(dt: datetime | None) -> datetime | None:
    """UTC → hora de Bolivia, sin zona (Excel no admite fechas con zona horaria)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(local_tz()).replace(tzinfo=None)


def now_local() -> datetime:
    return local(datetime.now(timezone.utc))  # type: ignore[return-value]


def yes_no(v: bool) -> str:
    return "Sí" if v else "No"


def mask_ci(value: str) -> str:
    value = str(value)
    return f"***{value[-3:]}" if len(value) > 3 else "***"


def _in_period(col, stmt, ctx: Ctx):
    start, end = day_range(ctx.desde, ctx.hasta)
    if start:
        stmt = stmt.where(col >= start)
    if end:
        stmt = stmt.where(col < end)
    return stmt


def _cap(rows: list, ctx: Ctx) -> tuple[list, bool]:
    return (rows[: ctx.max_rows], True) if len(rows) > ctx.max_rows else (rows, False)


def _count_by(items: list[str], labels: dict[str, str] | None = None) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for i in items:
        counts[i] = counts.get(i, 0) + 1
    return [((labels or {}).get(k, k), v) for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]


# ------------------------------------------------------------ constructores ----


def build_expedientes(db: Session, ctx: Ctx) -> Table:
    stmt = _in_period(Expediente.created_at, select(Expediente).order_by(Expediente.created_at.desc()), ctx)
    exps = list(db.scalars(stmt))
    rows = []
    for e in exps:
        summ = summarize(evaluate_expediente(e.documents))
        minutes = None
        if e.audit_started_at and e.audit_completed_at:
            minutes = round((e.audit_completed_at - e.audit_started_at).total_seconds() / 60, 1)
        rows.append([
            e.family.code, e.family.display_name, e.family.city, STATUS_LABEL.get(e.status, e.status),
            REJAP_LABEL.get(e.rejap_status, e.rejap_status), f"{summ['cumple']}/{summ['total']}",
            round(summ["progress"] * 100), local(e.created_at), local(e.audit_started_at),
            local(e.audit_completed_at), minutes, e.validated_by or "—", local(e.validated_at),
        ])
    rows, trunc = _cap(rows, ctx)
    return Table(
        "expedientes", "Expedientes", [
            "Código", "Familia", "Ciudad", "Estado", "REJAP", "Requisitos", "Avance (%)", "Creado",
            "Inicio auditoría", "Fin auditoría", "Duración auditoría (min)", "Validado por", "Validado el",
        ], rows,
        summary=[("Total de expedientes", len(exps))] + _count_by([e.status for e in exps], STATUS_LABEL),
        sheet="Expedientes", truncated=trunc,
    )


def build_documentos(db: Session, ctx: Ctx) -> Table:
    stmt = _in_period(Document.uploaded_at, select(Document).order_by(Document.uploaded_at.desc()), ctx)
    docs = list(db.scalars(stmt))
    rows = []
    for d in docs:
        v = d.verification or {}
        checks = v.get("checks") or []
        detected = REQUIREMENT_BY_KEY.get(v.get("detected_type") or "")
        declared = REQUIREMENT_BY_KEY.get(d.doc_type)
        rows.append([
            d.expediente.family.code, declared.label if declared else d.doc_type,
            detected.label if detected else "No identificado", d.filename, d.ocr_engine,
            round(d.confidence * 100), sum(1 for c in checks if c.get("level") == "error"),
            sum(1 for c in checks if c.get("level") == "warn"), d.uploaded_by, local(d.uploaded_at),
        ])
    rows, trunc = _cap(rows, ctx)
    return Table(
        "documentos", "Documentos cargados", [
            "Familia", "Tipo declarado", "Tipo detectado", "Archivo", "Motor OCR", "Confianza (%)",
            "Errores", "Alertas", "Cargado por", "Fecha de carga",
        ], rows,
        summary=[("Total de documentos", len(docs))] + _count_by(
            [(REQUIREMENT_BY_KEY[d.doc_type].label if d.doc_type in REQUIREMENT_BY_KEY else d.doc_type) for d in docs]
        ),
        sheet="Documentos", truncated=trunc,
    )


def build_familias(db: Session, ctx: Ctx) -> Table:
    fams = list(db.scalars(select(Family).order_by(Family.code)))
    state = {e.family_id: e.status for e in db.scalars(select(Expediente))}
    rows = [[
        f.code, f.display_name, f.city, f.pref_age_min, f.pref_age_max, yes_no(f.accepts_siblings),
        OPENNESS.get(f.special_needs_openness, f.special_needs_openness), f.experience_years,
        yes_no(f.has_children), f.household_size, f.home_stability,
        {"any": "Indistinto", "f": "Niña", "m": "Niño"}.get(f.pref_gender, f.pref_gender),
        STATUS_LABEL.get(state.get(f.id, ""), "Sin expediente"),
    ] for f in fams]
    return Table(
        "familias", "Familias postulantes", [
            "Código", "Familia", "Ciudad", "Edad mín.", "Edad máx.", "Acepta hermanos", "Apertura a necesidades",
            "Años de experiencia", "Tiene hijos", "Personas en el hogar", "Estabilidad (0-2)",
            "Preferencia de género", "Estado del expediente",
        ], rows,
        summary=[("Total de familias", len(fams)), ("Con expediente", len(state)), ("Sin expediente", len(fams) - len(state))],
        sheet="Familias",
    )


def build_ninos(db: Session, ctx: Ctx) -> Table:
    kids = list(db.scalars(select(Child).order_by(Child.code)))
    rows = [[
        c.code, c.alias, c.age, {"f": "Niña", "m": "Niño"}.get(c.gender, c.gender), yes_no(c.has_sibling_group),
        OPENNESS.get(c.special_needs_level, c.special_needs_level),
        {0: "No", 1: "Sí", 2: "Imprescindible"}.get(c.needs_experienced_family, c.needs_experienced_family),
        c.needs_stability, c.years_institutionalized, c.city,
    ] for c in kids]
    return Table(
        "ninos", "Niñas, niños y adolescentes en espera", [
            "Código", "Iniciales", "Edad", "Género", "Grupo de hermanos", "Necesidades especiales",
            "Requiere familia con experiencia", "Necesita estabilidad (0-2)", "Años institucionalizado/a", "Ciudad",
        ], rows,
        summary=[("Total de perfiles", len(kids)), ("Con grupo de hermanos", sum(1 for c in kids if c.has_sibling_group))],
        note="Solo iniciales y rasgos generales: este reporte no incluye nombres ni datos de su situación legal.",
        sheet="Niños",
    )


def build_vinculaciones(db: Session, ctx: Ctx) -> Table:
    stmt = _in_period(MatchDecision.decided_at, select(MatchDecision).order_by(MatchDecision.decided_at.desc()), ctx)
    decs = list(db.scalars(stmt))
    fam = {f.id: f for f in db.scalars(select(Family))}
    kid = {c.id: c for c in db.scalars(select(Child))}
    rows = [[
        local(d.decided_at), fam[d.family_id].code, fam[d.family_id].display_name, kid[d.child_id].code,
        kid[d.child_id].alias, round(d.score, 1),
        "Validada" if d.decision == "validada" else "Descartada", d.note or "—", d.decided_by,
    ] for d in decs]
    rows, trunc = _cap(rows, ctx)
    return Table(
        "vinculaciones", "Decisiones de vinculación", [
            "Fecha", "Cód. familia", "Familia", "Cód. menor", "Iniciales", "Compatibilidad (%)", "Decisión", "Nota",
            "Decidido por",
        ], rows,
        summary=[("Total de decisiones", len(decs)), ("Validadas", sum(1 for d in decs if d.decision == "validada")),
                 ("Descartadas", sum(1 for d in decs if d.decision == "descartada"))],
        note="La IA solo sugiere: cada vinculación corresponde a una decisión humana registrada.",
        sheet="Vinculaciones", truncated=trunc,
    )


def build_intereses(db: Session, ctx: Ctx) -> Table:
    stmt = _in_period(
        InterestExpression.created_at, select(InterestExpression).order_by(InterestExpression.created_at.desc()), ctx
    )
    items = list(db.scalars(stmt))
    fam = {f.id: f for f in db.scalars(select(Family))}
    kid = {c.id: c for c in db.scalars(select(Child))}
    rows = [[
        local(i.created_at), fam[i.family_id].code, fam[i.family_id].display_name, kid[i.child_id].code,
        kid[i.child_id].alias, i.note or "—", "Pendiente" if i.status == "pendiente" else "En revisión",
    ] for i in items]
    rows, trunc = _cap(rows, ctx)
    return Table(
        "intereses", "Interés manifestado por familias", [
            "Fecha", "Cód. familia", "Familia", "Cód. menor", "Iniciales", "Nota de la familia", "Estado",
        ], rows,
        summary=[("Total de manifestaciones", len(items))],
        note="Manifestar interés no vincula a nadie: el equipo técnico evalúa y decide.",
        sheet="Intereses", truncated=trunc,
    )


def build_eficiencia(db: Session, ctx: Ctx) -> Table:
    m = compute_metrics(db)
    rows: list[list[Any]] = [
        ["Expedientes totales", m["expedientes_total"]],
        ["Auditorías completadas", m["auditorias_completadas"]],
        ["Tiempo promedio con la plataforma (min)", m["tiempo_promedio_plataforma_min"] if m["tiempo_promedio_plataforma_min"] is not None else "—"],
        ["Tiempo línea base manual (min)", m["tiempo_base_manual_min"]],
        ["Reducción de tiempo (%)", m["reduccion_pct"] if m["reduccion_pct"] is not None else "—"],
        ["Vinculaciones validadas", m["vinculaciones_validadas"]],
        ["Vinculaciones descartadas", m["vinculaciones_descartadas"]],
        ["Documentos cargados", db.scalar(select(func.count(Document.id))) or 0],
        ["Familias registradas", db.scalar(select(func.count(Family.id))) or 0],
        ["Perfiles de niñas/niños", db.scalar(select(func.count(Child.id))) or 0],
        ["Intereses manifestados", db.scalar(select(func.count(InterestExpression.id))) or 0],
    ]
    rows += [[f"Expedientes · {STATUS_LABEL.get(k, k)}", v] for k, v in m["por_estado"].items()]
    rows += [[f"REJAP · {REJAP_LABEL.get(k, k)}", v] for k, v in m["por_rejap"].items()]
    return Table(
        "eficiencia", "Indicadores de eficiencia", ["Indicador", "Valor"], rows,
        note=m["nota"] + " Los indicadores corresponden a todo el historial (no se filtran por período).",
        sheet="Eficiencia",
    )


def build_usuarios(db: Session, ctx: Ctx) -> Table:
    users = list(db.scalars(select(User).order_by(User.role, User.username)))
    last = dict(db.execute(
        select(AuditLog.username, func.max(AuditLog.created_at)).where(AuditLog.action == "LOGIN").group_by(AuditLog.username)
    ).all())
    fam = {f.id: f.code for f in db.scalars(select(Family))}
    rows = [[
        u.username, u.full_name, ROLE_LABEL.get(u.role.value, u.role.value), yes_no(u.active),
        mask_email(u.email) if u.email else "—", fam.get(u.family_id, "—") if u.family_id else "—",
        local(last.get(u.username)) or "Nunca",
    ] for u in users]
    return Table(
        "usuarios", "Usuarios del sistema", [
            "Usuario", "Nombre", "Rol", "Activo", "Correo (enmascarado)", "Familia", "Último ingreso",
        ], rows,
        summary=[("Total de usuarios", len(users))] + _count_by([u.role.value for u in users], ROLE_LABEL),
        note="Contiene datos del personal: reporte reservado al rol más alto. Los correos van enmascarados.",
        sheet="Usuarios",
    )


def build_bitacora(db: Session, ctx: Ctx) -> Table:
    f = {**ctx.log_filters, "desde": ctx.desde, "hasta": ctx.hasta}
    stmt = filtered(select(AuditLog), **f).order_by(AuditLog.id.desc()).limit(ctx.max_rows + 1)
    logs = list(db.scalars(stmt))
    trunc = len(logs) > ctx.max_rows
    logs = logs[: ctx.max_rows]
    rows = [[
        local(l.created_at), logtext.actor(l.username), ROLE_LABEL.get(l.role or "", l.role or "—"),
        "Petición al sistema" if l.category == "http" else "Evento", logtext.title(l), logtext.describe(l),
        LEVEL_LABEL[severity(l.action, l.status_code)], l.ip or "—",
        l.action, l.detail or "—", l.method or "—", l.path or "—",
        l.status_code if l.status_code is not None else "—", l.duration_ms if l.duration_ms is not None else "—",
        l.request_id or "—",
    ] for l in logs]
    levels = _count_by([severity(l.action, l.status_code) for l in logs], LEVEL_LABEL)
    return Table(
        "bitacora", "Bitácora de accesos y acciones", [
            "Fecha", "Usuario", "Rol", "Tipo", "Qué hizo", "Descripción", "Nivel", "IP",
            "Código de acción", "Detalle técnico", "Método", "Ruta", "HTTP", "Duración (ms)", "ID petición",
        ], rows,
        summary=[("Registros incluidos", len(logs))] + [(f"Nivel · {k}", v) for k, v in levels]
        + [(f"Acción · {a}", n) for a, n in _count_by([logtext.title(l) for l in logs])[:8]],
        note="Contiene IPs y actividad de todo el personal: reporte reservado al rol más alto.",
        sheet="Bitácora", truncated=trunc,
        pdf_hide=("Código de acción", "Detalle técnico", "Método", "Ruta", "HTTP", "Duración (ms)", "ID petición"),
    )


# sección → (constructor, solo_rol_alto, admite_período)
SECTIONS: dict[str, tuple[Callable[[Session, Ctx], Table], bool, bool]] = {
    "expedientes": (build_expedientes, False, True),
    "documentos": (build_documentos, False, True),
    "familias": (build_familias, False, False),
    "ninos": (build_ninos, False, False),
    "vinculaciones": (build_vinculaciones, False, True),
    "intereses": (build_intereses, False, True),
    "eficiencia": (build_eficiencia, False, False),
    "usuarios": (build_usuarios, True, False),
    "bitacora": (build_bitacora, True, True),
}
SECTION_TITLES = {
    "expedientes": "Expedientes y su estado de auditoría",
    "documentos": "Documentos cargados, OCR y alertas",
    "familias": "Familias postulantes y sus preferencias",
    "ninos": "Perfiles de niñas, niños y adolescentes",
    "vinculaciones": "Decisiones humanas de vinculación",
    "intereses": "Interés manifestado por las familias",
    "eficiencia": "Tiempos de auditoría e indicadores",
    "usuarios": "Cuentas, roles y último ingreso",
    "bitacora": "Todos los accesos y acciones del sistema",
}
# Qué secciones forman el reporte general (la bitácora y los usuarios solo si quien pide es el rol alto).
GENERAL_PUBLIC = ["eficiencia", "expedientes", "documentos", "vinculaciones", "intereses"]
GENERAL_RESTRICTED = ["usuarios", "bitacora"]


# ------------------------------------------------------------------- Excel ----

_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_FONT = "Arial"


def _sheet_name(raw: str, used: set[str]) -> str:
    name = re.sub(r"[\[\]:*?/\\]", " ", raw).strip()[:31] or "Hoja"
    base, n = name, 2
    while name.lower() in used:
        name = f"{base[:28]} {n}"
        n += 1
    used.add(name.lower())
    return name


def _put(ws, row: int, col: int, value: Any, **style):
    """Escribe un valor garantizando que el texto nunca se interprete como fórmula."""
    if isinstance(value, str):
        value = _ILLEGAL.sub("", value)
        cell = ws.cell(row=row, column=col)
        cell.value = value
        if value.startswith(_FORMULA_START):
            cell.data_type = "s"  # texto, aunque empiece con «=»
    else:
        cell = ws.cell(row=row, column=col, value=value)
    for k, v in style.items():
        setattr(cell, k, v)
    return cell


def to_xlsx(tables: list[Table], meta: Meta) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    head_font = Font(name=_FONT, bold=True, color="FFFFFF", size=10)
    head_fill = PatternFill("solid", start_color="1E3A8A")
    body_font = Font(name=_FONT, size=10)
    thin = Side(style="thin", color="D1D5DB")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(vertical="top", wrap_text=True)

    wb = Workbook()
    summary_ws = wb.active
    summary_ws.title = "Resumen"
    used = {"resumen"}

    # --- hojas de datos
    sheet_names: list[str] = []
    for t in tables:
        ws = wb.create_sheet(_sheet_name(t.sheet or t.title, used))
        sheet_names.append(ws.title)
        for c, name in enumerate(t.columns, 1):
            _put(ws, 1, c, name, font=head_font, fill=head_fill, border=border,
                 alignment=Alignment(vertical="center", wrap_text=True, horizontal="center"))
        widths = [len(n) + 2 for n in t.columns]
        for r, row in enumerate(t.rows, 2):
            for c, v in enumerate(row, 1):
                if v is None or v == "":
                    v = "—"
                cell = _put(ws, r, c, v, font=body_font, border=border, alignment=wrap)
                if isinstance(v, datetime):
                    cell.number_format = "dd/mm/yyyy hh:mm"
                    widths[c - 1] = max(widths[c - 1], 17)
                elif isinstance(v, float):
                    cell.number_format = "0.0"
                    widths[c - 1] = max(widths[c - 1], 8)
                else:
                    widths[c - 1] = max(widths[c - 1], min(len(str(v)), 60) + 2)
        for c, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(c)].width = min(max(w, 9), 62)
        ws.freeze_panes = "A2"
        if t.rows:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(t.columns))}{len(t.rows) + 1}"
        ws.row_dimensions[1].height = 32
        ws.sheet_view.zoomScale = 100
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = "1:1"

    # --- hoja de resumen
    ws = summary_ws
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 46
    ws.column_dimensions["C"].width = 16
    _put(ws, 1, 1, INSTITUTION, font=Font(name=_FONT, size=9, color="6B7280"))
    _put(ws, 2, 1, meta.title, font=Font(name=_FONT, size=16, bold=True, color="1E3A8A"))
    info = [("Generado por", meta.generated_by), ("Fecha y hora (Bolivia, UTC-4)", meta.generated_at.strftime("%d/%m/%Y %H:%M")),
            ("Período", meta.period)]
    if meta.filters:
        info.append(("Filtros", meta.filters))
    r = 4
    for k, v in info:
        _put(ws, r, 1, k, font=Font(name=_FONT, size=10, bold=True))
        _put(ws, r, 2, v, font=body_font)
        r += 1
    r += 1
    for c, h in enumerate(("Hoja", "Contenido", "Registros"), 1):
        _put(ws, r, c, h, font=head_font, fill=head_fill, border=border)
    r += 1
    for t, name in zip(tables, sheet_names):
        _put(ws, r, 1, name, font=body_font, border=border)
        _put(ws, r, 2, t.title, font=body_font, border=border)
        # Conteo con fórmula: se actualiza si alguien agrega o borra filas en la hoja.
        cell = ws.cell(row=r, column=3, value=f"=COUNTA('{name}'!A:A)-1")
        cell.font, cell.border = body_font, border
        r += 1
    r += 1
    for t in tables:
        if not (t.summary or t.note or t.truncated):
            continue
        _put(ws, r, 1, f"Resumen · {t.title}", font=Font(name=_FONT, size=11, bold=True, color="1E3A8A"))
        r += 1
        for k, v in t.summary:
            _put(ws, r, 1, k, font=body_font)
            _put(ws, r, 2, v, font=body_font, alignment=Alignment(horizontal="left"))
            r += 1
        if t.truncated:
            _put(ws, r, 1, f"Atención: se incluyeron solo las {len(t.rows):,} filas más recientes.".replace(",", "."),
                 font=Font(name=_FONT, size=10, bold=True, color="B45309"))
            r += 1
        if t.note:
            _put(ws, r, 1, t.note, font=Font(name=_FONT, size=9, italic=True, color="6B7280"))
            r += 1
        r += 1
    _put(ws, r, 1, "Documento confidencial. Datos sintéticos de demostración; la decisión final es siempre del personal técnico.",
         font=Font(name=_FONT, size=9, italic=True, color="6B7280"))

    wb.properties.title = meta.title
    wb.properties.creator = "Plataforma SEDEGES Adopciones"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------- PDF ----

_BRAND = "#1E3A8A"
_ZEBRA = "#F3F4F6"


_TRANSLIT = {"→": "->", "←": "<-", "≥": ">=", "≤": "<=", "✓": "OK", "✕": "X", "\u00a0": " ", "\u200b": ""}


def _latin(text: str) -> str:
    """La fuente estándar del PDF solo dibuja Latin-1/Windows-1252: se transliteran los símbolos comunes."""
    for k, v in _TRANSLIT.items():
        text = text.replace(k, v)
    return text.encode("cp1252", "replace").decode("cp1252")


def _pdf_text(value: Any) -> str:
    """Texto seguro para reportlab: escapa marcas y reemplaza lo que la fuente estándar no dibuja."""
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return yes_no(value)
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y %H:%M")
    if isinstance(value, float):
        return f"{value:.1f}"
    return escape(_latin(_ILLEGAL.sub("", str(value))))


def _canvas_class(footer: str, header: str):
    from reportlab.pdfgen import canvas

    class NumberedCanvas(canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved: list[dict] = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                self._decorate(total)
                super().showPage()
            super().save()

        def _decorate(self, total: int):
            w, h = self._pagesize
            self.setFont("Helvetica", 7.5)
            self.setFillColor(colors_hex("#6B7280"))
            self.drawString(28, h - 20, _latin(header))
            self.setStrokeColor(colors_hex("#D1D5DB"))
            self.line(28, h - 24, w - 28, h - 24)
            self.line(28, 28, w - 28, 28)
            self.drawString(28, 17, _latin(footer))
            self.drawRightString(w - 28, 17, f"Página {self._pageNumber} de {total}")

    return NumberedCanvas


def colors_hex(h: str):
    from reportlab.lib.colors import HexColor

    return HexColor(h)


def _styles():
    from reportlab.lib.styles import ParagraphStyle

    return {
        "title": ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=colors_hex(_BRAND)),
        "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=colors_hex(_BRAND),
                             spaceBefore=10, spaceAfter=4, keepWithNext=1),
        "small": ParagraphStyle("s", fontName="Helvetica", fontSize=8.5, leading=11, textColor=colors_hex("#374151")),
        "note": ParagraphStyle("n", fontName="Helvetica-Oblique", fontSize=8, leading=10, textColor=colors_hex("#6B7280")),
        "warn": ParagraphStyle("w", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors_hex("#B45309")),
    }


def _kv_table(pairs: list[tuple[str, Any]], width: float, st, key_ratio: float = 0.32):
    from reportlab.platypus import Paragraph, Table as RLTable, TableStyle
    from reportlab.lib.styles import ParagraphStyle

    key_style = ParagraphStyle("k", parent=st["small"], fontName="Helvetica-Bold")
    data = [[Paragraph(_pdf_text(k), key_style), Paragraph(_pdf_text(v), st["small"])] for k, v in pairs]
    t = RLTable(data, colWidths=[width * key_ratio, width * (1 - key_ratio)], hAlign="LEFT")
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors_hex("#E5E7EB")),
    ]))
    return t


def _data_table(t: Table, width: float, st):
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, Table as RLTable, TableStyle

    n = len(t.columns)
    size = 7.2 if n >= 11 else 7.8 if n >= 8 else 8.6
    cell = ParagraphStyle("c", fontName="Helvetica", fontSize=size, leading=size + 2.2, textColor=colors_hex("#111827"))
    head = ParagraphStyle("hd", parent=cell, fontName="Helvetica-Bold", textColor=colors_hex("#FFFFFF"))
    sample = t.rows[:200]
    weights = []
    for i, name in enumerate(t.columns):
        longest = max([len(_pdf_text_plain(r[i])) for r in sample] + [0])
        longest_head_word = max(len(w) for w in name.split()) if name.split() else 4
        weights.append(max(min(max(longest, longest_head_word), 34) + 2, 6))
    width = width * {1: 0.4, 2: 0.62, 3: 0.8}.get(n, 1.0)  # pocas columnas: no estirar la tabla a todo el ancho
    scale = width / sum(weights)
    col_widths = [w * scale for w in weights]
    data = [[Paragraph(_pdf_text(c), head) for c in t.columns]]
    for r in t.rows:
        data.append([Paragraph(_pdf_text(v), cell) for v in r])
    tbl = RLTable(data, colWidths=col_widths, repeatRows=1, hAlign="LEFT")
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors_hex(_BRAND)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors_hex("#E5E7EB")),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]
    for i in range(2, len(data), 2):
        style.append(("BACKGROUND", (0, i), (-1, i), colors_hex(_ZEBRA)))
    tbl.setStyle(TableStyle(style))
    return tbl


def _pdf_text_plain(v: Any) -> str:
    if isinstance(v, datetime):
        return "00/00/0000 00:00"
    return "—" if v is None or v == "" else str(v)


def _intro(meta: Meta, st, width: float, extra: list[tuple[str, Any]] | None = None):
    from reportlab.platypus import Paragraph, Spacer

    pairs = [("Generado por", meta.generated_by), ("Fecha y hora", meta.generated_at.strftime("%d/%m/%Y %H:%M") + " (Bolivia, UTC-4)"),
             ("Período", meta.period)]
    if meta.filters:
        pairs.append(("Filtros", meta.filters))
    pairs += extra or []
    return [Paragraph(_pdf_text(meta.title), st["title"]), Spacer(1, 6), _kv_table(pairs, width, st), Spacer(1, 6)]


def _table_flowables(t: Table, st, width: float, *, heading: bool, max_pdf_rows: int):
    from reportlab.platypus import Paragraph, Spacer

    out: list = []
    if heading:
        out.append(Paragraph(_pdf_text(t.title), st["h2"]))
    if t.summary:
        out += [_kv_table(t.summary, min(width, 420), st, key_ratio=0.62), Spacer(1, 6)]
    shown = t
    if t.pdf_hide:
        keep = [i for i, c in enumerate(t.columns) if c not in t.pdf_hide]
        shown = Table(t.key, t.title, [t.columns[i] for i in keep], [[r[i] for i in keep] for r in t.rows])
        out_note = "El PDF muestra las columnas principales; el Excel incluye además el detalle técnico (código, ruta, método, HTTP, duración e ID de petición)."
        t = Table(t.key, t.title, t.columns, t.rows, t.summary, t.sheet, (t.note + " " + out_note).strip(), t.truncated)
    if len(shown.rows) > max_pdf_rows:
        shown = Table(shown.key, shown.title, shown.columns, shown.rows[:max_pdf_rows])
        out.append(Paragraph(
            f"Se muestran las primeras {max_pdf_rows} de {len(t.rows)} filas. Descarga el Excel para ver todas.", st["warn"]))
        out.append(Spacer(1, 3))
    elif t.truncated:
        out.append(Paragraph("El reporte alcanzó el máximo de filas; se incluyen las más recientes.", st["warn"]))
    if shown.rows:
        out.append(_data_table(shown, width, st))
    else:
        out.append(Paragraph("Sin registros para los filtros elegidos.", st["small"]))
    if t.note:
        out += [Spacer(1, 4), Paragraph(_pdf_text(t.note), st["note"])]
    return out


def _build_pdf(story_builder: Callable[[float, dict], list], meta: Meta, landscape_mode: bool) -> bytes:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate

    page = landscape(A4) if landscape_mode else A4
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=28, rightMargin=28, topMargin=36, bottomMargin=38,
                            title=meta.title, author="Plataforma SEDEGES Adopciones")
    width = page[0] - 56
    story = story_builder(width, _styles())
    canvas_cls = _canvas_class("Documento confidencial · datos sintéticos de demostración", INSTITUTION)
    doc.build(story, canvasmaker=canvas_cls)
    return buf.getvalue()


def to_pdf(tables: list[Table], meta: Meta, max_pdf_rows: int | None = None) -> bytes:
    cap = max_pdf_rows or settings.report_max_rows_pdf
    wide = any(len(t.columns) > 5 for t in tables)

    def story(width: float, st: dict) -> list:
        from reportlab.platypus import PageBreak

        flow = _intro(meta, st, width)
        for i, t in enumerate(tables):
            if i and len(tables) > 1 and t.rows and len(t.rows) > 8:
                flow.append(PageBreak())
            flow += _table_flowables(t, st, width, heading=len(tables) > 1, max_pdf_rows=cap)
        return flow

    return _build_pdf(story, meta, wide)


# ------------------------------------------------- PDF detallado de un expediente ----


def expediente_pdf(db: Session, exp: Expediente, meta: Meta, include_trace: bool) -> bytes:
    """Ficha completa de un expediente: familia, estado, requisitos, documentos, REJAP, validación y (opcional) trazabilidad."""
    results = evaluate_expediente(exp.documents)
    summ = summarize(results)
    fam = exp.family

    def story(width: float, st: dict) -> list:
        from reportlab.platypus import Paragraph, Spacer

        flow = _intro(meta, st, width, [("Expediente", f"N.º {exp.id} · {fam.code}")])
        flow += [Paragraph("1. Familia postulante", st["h2"]), _kv_table([
            ("Código", fam.code), ("Nombre", fam.display_name), ("Ciudad", fam.city),
            ("Edad preferida del menor", f"{fam.pref_age_min} a {fam.pref_age_max} años"),
            ("Acepta hermanos", yes_no(fam.accepts_siblings)),
            ("Apertura a necesidades especiales", OPENNESS.get(fam.special_needs_openness, "—")),
            ("Experiencia con niñez (años)", fam.experience_years), ("Tiene hijos", yes_no(fam.has_children)),
            ("Personas en el hogar", fam.household_size),
        ], width, st)]
        timeline = [
            ("Estado actual", STATUS_LABEL.get(exp.status, exp.status)),
            ("Creado", local(exp.created_at)), ("Inicio de la auditoría", local(exp.audit_started_at)),
            ("Fin de la auditoría", local(exp.audit_completed_at)),
            ("Consulta REJAP (simulada)", REJAP_LABEL.get(exp.rejap_status, exp.rejap_status)),
            ("Referencia REJAP", exp.rejap_reference or "—"), ("Fecha de la consulta", local(exp.rejap_checked_at)),
            ("Validado por", exp.validated_by or "—"), ("Validado el", local(exp.validated_at)),
        ]
        if exp.audit_started_at and exp.audit_completed_at:
            mins = (exp.audit_completed_at - exp.audit_started_at).total_seconds() / 60
            timeline.append(("Duración de la auditoría", f"{mins:.1f} min (línea base manual: {exp.manual_baseline_minutes} min)"))
        flow += [Paragraph("2. Estado y cronología", st["h2"]), _kv_table(timeline, width, st)]

        req_rows = [[
            r.label, REQ_STATUS_LABEL.get(r.status, r.status),
            f"{round(r.confidence * 100)}%" if r.confidence is not None else "—",
            mask_ci(r.fields["numero_ci"]) if r.fields.get("numero_ci") else "—",
            "; ".join(r.issues) if r.issues else "Sin observaciones",
        ] for r in results]
        flow += [Paragraph(f"3. Requisitos documentales ({summ['cumple']} de {summ['total']} cumplidos)", st["h2"]),
                 _data_table(Table("req", "", ["Requisito", "Estado", "Confianza OCR", "N.º de CI", "Observaciones"], req_rows), width, st)]

        docs = sorted(exp.documents, key=lambda d: d.uploaded_at, reverse=True)
        doc_rows = []
        for d in docs:
            checks = (d.verification or {}).get("checks") or []
            label = REQUIREMENT_BY_KEY[d.doc_type].label if d.doc_type in REQUIREMENT_BY_KEY else d.doc_type
            doc_rows.append([label, d.filename, d.ocr_engine, f"{round(d.confidence * 100)}%",
                             "; ".join(c.get("message", "") for c in checks) or "—", d.uploaded_by, local(d.uploaded_at)])
        flow.append(Paragraph(f"4. Documentos cargados ({len(docs)})", st["h2"]))
        flow.append(_data_table(Table("docs", "", ["Tipo", "Archivo", "Motor OCR", "Confianza", "Alertas de verificación",
                                                   "Cargado por", "Fecha"], doc_rows), width, st)
                    if doc_rows else Paragraph("Aún no se cargaron documentos.", st["small"]))

        if include_trace:
            logs = list(db.scalars(
                select(AuditLog).where(AuditLog.category == "evento", AuditLog.detail.like(f"%expediente={exp.id}%"))
                .order_by(AuditLog.id.desc()).limit(200)
            ))
            flow.append(Paragraph("5. Trazabilidad del expediente (eventos registrados)", st["h2"]))
            trace_rows = [[local(l.created_at), logtext.actor(l.username), logtext.title(l), logtext.describe(l), l.ip or "—"] for l in logs]
            flow.append(_data_table(Table("trace", "", ["Fecha", "Usuario", "Qué hizo", "Descripción", "IP"], trace_rows), width, st)
                        if trace_rows else Paragraph("Sin eventos registrados.", st["small"]))
        flow += [Spacer(1, 8), Paragraph(
            "La plataforma verifica y sugiere; la validez legal de cada documento y la decisión final las determina el personal técnico. "
            "Los números de cédula se muestran enmascarados.", st["note"])]
        return flow

    return _build_pdf(story, meta, True)
