"""Bitácora total (solo supervisor) y reportes Excel/PDF."""
import io
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader

from app.db.models import AuditLog
from app.db.session import SessionLocal
from app.main import app
from app.routers import auth as auth_router
from app.services import reports as rp


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _reset_limits():
    for d in (auth_router._failures, auth_router._ip_failures):
        d.clear()


def login(client, user, password="demo1234"):
    r = client.post("/api/auth/login", data={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def sheets(resp):
    return load_workbook(io.BytesIO(resp.content))


def pdf_text(resp) -> str:
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(resp.content)).pages)


# ------------------------------------------------------------- bitácora total ----


def test_every_api_request_is_logged_with_user_ip_and_status(client):
    tec = login(client, "tecnico")
    client.get("/api/expedientes", headers=tec)
    client.get("/api/expedientes/999999", headers=tec)  # 404
    client.get("/api/expedientes")  # sin sesión: 401 anónimo
    sup = login(client, "supervisor")
    rows = client.get("/api/audit-log?categoria=http&limit=500", headers=sup).json()

    ok = next(r for r in rows if r["path"] == "/api/expedientes" and r["username"] == "tecnico")
    assert ok["method"] == "GET" and ok["status_code"] == 200 and ok["role"] == "tecnico"
    assert ok["ip"] and ok["request_id"] and ok["duration_ms"] is not None and ok["level"] == "info"
    notfound = next(r for r in rows if r["path"] == "/api/expedientes/999999")
    assert notfound["status_code"] == 404 and notfound["level"] == "warn"
    anon = next(r for r in rows if r["path"] == "/api/expedientes" and r["status_code"] == 401)
    assert anon["username"] == "anonimo"


def test_events_share_request_id_with_their_http_row(client):
    tec = login(client, "tecnico")
    client.get("/api/families", headers=tec)
    with SessionLocal() as db:
        login_event = db.query(AuditLog).filter_by(action="LOGIN", username="tecnico").order_by(AuditLog.id.desc()).first()
        assert login_event.ip and login_event.request_id
        http = db.query(AuditLog).filter_by(category="http", request_id=login_event.request_id).first()
        assert http is not None and http.path == "/api/auth/login"


def test_log_never_stores_passwords_tokens_or_query_strings(client):
    client.post("/api/auth/login", data={"username": "tecnico", "password": "SuperSecreta999"})
    client.post("/api/auth/forgot-password", json={"identifier": "tecnico"})
    client.get("/api/expedientes?token=ABC123SECRETO")
    with SessionLocal() as db:
        blob = " ".join(f"{l.detail} {l.path}" for l in db.query(AuditLog).all())
    assert "SuperSecreta999" not in blob and "ABC123SECRETO" not in blob


def test_audit_log_only_for_highest_role(client):
    for user in ("tecnico", "auditor", "familia1"):
        h = login(client, user)
        assert client.get("/api/audit-log", headers=h).status_code == 403, user
        assert client.get("/api/audit-log/resumen", headers=h).status_code == 403, user
    assert client.get("/api/audit-log").status_code == 401


def test_audit_log_filters_pagination_and_summary(client):
    sup = login(client, "supervisor")
    client.post("/api/auth/login", data={"username": "tecnico", "password": "mala"})
    all_ = client.get("/api/audit-log?limit=500", headers=sup)
    total = int(all_.headers["X-Total-Count"])
    assert total >= len(all_.json()) > 5

    warn = client.get("/api/audit-log?nivel=warn&limit=500", headers=sup).json()
    assert warn and all(r["level"] == "warn" for r in warn)
    assert any(r["action"] == "LOGIN_FALLIDO" for r in warn)

    # Paginación por cursor: estable aunque cada consulta agregue filas nuevas a la bitácora.
    page1 = client.get("/api/audit-log?limit=3", headers=sup).json()
    page2 = client.get(f"/api/audit-log?limit=3&antes_de={min(r['id'] for r in page1)}", headers=sup).json()
    assert len(page2) == 3 and max(r["id"] for r in page2) < min(r["id"] for r in page1)

    by_user = client.get("/api/audit-log?usuario=TECNICO&limit=500", headers=sup).json()
    assert by_user and all(r["username"] == "tecnico" for r in by_user)
    assert client.get("/api/audit-log?q=LOGIN_FALLIDO", headers=sup).json()
    assert client.get("/api/audit-log?desde=2001-01-01&hasta=2001-01-31", headers=sup).json() == []
    assert client.get("/api/audit-log?nivel=urgente", headers=sup).status_code == 422
    assert client.get("/api/audit-log?limit=9999", headers=sup).status_code == 422

    s = client.get("/api/audit-log/resumen", headers=sup).json()
    assert s["total"] >= total - 5 and set(s["por_nivel"]) == {"info", "warn", "error"} and "tecnico" in s["usuarios"]
    assert {"codigo": "LOGIN", "etiqueta": "Inicio de sesión"} in s["acciones"]


def test_reading_the_log_is_itself_logged_without_noise(client):
    sup = login(client, "supervisor")
    client.get("/api/audit-log", headers=sup)
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="BITACORA_CONSULTADA", username="supervisor").count() >= 1
        assert db.query(AuditLog).filter(AuditLog.path.like("/api/audit-log%")).count() == 0


# ------------------------------------------------------------------- reportes ----

OPERATIVE = ["expedientes", "documentos", "familias", "ninos", "vinculaciones", "intereses", "eficiencia"]


def test_report_catalog_depends_on_role(client):
    sup = {r["key"] for r in client.get("/api/reports", headers=login(client, "supervisor")).json()}
    tec = {r["key"] for r in client.get("/api/reports", headers=login(client, "tecnico")).json()}
    assert sup == set(OPERATIVE) | {"usuarios", "bitacora"}
    assert tec == set(OPERATIVE)
    assert client.get("/api/reports", headers=login(client, "familia1")).status_code == 403
    assert client.get("/api/reports").status_code == 401


@pytest.mark.parametrize("section", OPERATIVE)
def test_each_section_exports_excel_and_pdf(client, section):
    h = login(client, "supervisor")
    x = client.get(f"/api/reports/{section}?formato=xlsx", headers=h)
    assert x.status_code == 200 and "spreadsheetml" in x.headers["content-type"]
    assert f"reporte_{section}_" in x.headers["content-disposition"] and x.headers["cache-control"] == "no-store"
    wb = sheets(x)
    assert wb.sheetnames[0] == "Resumen" and len(wb.sheetnames) == 2
    data = wb[wb.sheetnames[1]]
    assert data.freeze_panes == "A2"
    if section not in ("vinculaciones", "intereses"):  # estas dos pueden estar vacías en una base recién sembrada
        assert data.max_row >= 2  # encabezado + al menos una fila con datos de ejemplo
    p = client.get(f"/api/reports/{section}?formato=pdf", headers=h)
    assert p.status_code == 200 and p.content.startswith(b"%PDF") and "application/pdf" in p.headers["content-type"]
    assert "Página 1 de" in pdf_text(p)


def test_sensitive_reports_only_for_highest_role(client):
    for user in ("tecnico", "auditor"):
        h = login(client, user)
        for section in ("usuarios", "bitacora"):
            assert client.get(f"/api/reports/{section}?formato=xlsx", headers=h).status_code == 403
    assert client.get("/api/reports/familias", headers=login(client, "familia1")).status_code == 403
    sup = login(client, "supervisor")
    for section in ("usuarios", "bitacora"):
        assert client.get(f"/api/reports/{section}?formato=xlsx", headers=sup).status_code == 200
    users = sheets(client.get("/api/reports/usuarios?formato=xlsx", headers=sup))["Usuarios"]
    flat = " ".join(str(c.value) for row in users.iter_rows() for c in row)
    assert "tecnico@demo" not in flat and "t***o@demo.sedeges.local" in flat  # correos enmascarados
    assert "$2b$" not in flat  # nunca hashes de contraseña


def test_bitacora_report_respects_filters_and_is_logged(client):
    sup = login(client, "supervisor")
    r = client.get("/api/reports/bitacora?formato=xlsx&nivel=warn&usuario=tecnico", headers=sup)
    ws = sheets(r)["Bitácora"]
    header = [c.value for c in ws[1]]
    assert header[:3] == ["Fecha", "Usuario", "Rol"]
    levels = {row[header.index("Nivel")].value for row in ws.iter_rows(min_row=2)}
    assert levels <= {"Alerta"}
    with SessionLocal() as db:
        ev = db.query(AuditLog).filter_by(action="REPORTE_EXPORTADO").order_by(AuditLog.id.desc()).first()
        assert "seccion=bitacora" in ev.detail and ev.username == "supervisor" and ev.ip


def test_period_filter_and_validation(client):
    h = login(client, "tecnico")
    ws = sheets(client.get("/api/reports/expedientes?formato=xlsx&desde=2001-01-01&hasta=2001-01-31", headers=h))["Expedientes"]
    assert ws.max_row == 1  # solo el encabezado
    r = client.get("/api/reports/expedientes?desde=2026-05-10&hasta=2026-05-01", headers=h)
    assert r.status_code == 422
    assert client.get("/api/reports/inexistente", headers=h).status_code == 404
    assert client.get("/api/reports/expedientes?formato=docx", headers=h).status_code == 422


@pytest.mark.parametrize("name", ["=SUM(1+1).txt", "+1+1.txt", "-2+3.txt", "@SUM(1).txt"])
def test_excel_never_executes_formulas_from_user_text(client, name):
    tec = login(client, "tecnico")
    fam = next(e for e in client.get("/api/expedientes", headers=tec).json() if e["family"]["code"] == "FAM-006")
    up = client.post(
        f"/api/expedientes/{fam['id']}/documents", data={"doc_type": "certificado_salud"}, headers=tec,
        files={"file": (name, b"certificado de salud medico 01/01/2026", "text/plain")},
    )
    assert up.status_code == 200, up.text
    ws = sheets(client.get("/api/reports/documentos?formato=xlsx", headers=tec))["Documentos"]
    cells = [c for row in ws.iter_rows(min_row=2) for c in row if c.value == name]
    assert cells and all(c.data_type == "s" for c in cells)  # texto, nunca fórmula


def test_summary_sheet_counts_use_formulas(client):
    wb = load_workbook(io.BytesIO(client.get("/api/reports/expedientes?formato=xlsx", headers=login(client, "tecnico")).content))
    formulas = [c.value for row in wb["Resumen"].iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=COUNTA")]
    assert formulas == ["=COUNTA('Expedientes'!A:A)-1"]


def test_general_report_includes_restricted_sections_only_for_top_role(client):
    sup = sheets(client.get("/api/reports/general?formato=xlsx", headers=login(client, "supervisor")))
    tec = sheets(client.get("/api/reports/general?formato=xlsx", headers=login(client, "tecnico")))
    assert {"Usuarios", "Bitácora"} <= set(sup.sheetnames)
    assert not {"Usuarios", "Bitácora"} & set(tec.sheetnames)
    today = rp.now_local().date().isoformat()
    pdf = client.get(f"/api/reports/general?formato=pdf&desde=2026-01-01&hasta={today}", headers=login(client, "supervisor"))
    assert pdf.status_code == 200 and "Reporte general del sistema" in pdf_text(pdf)


def test_expediente_detail_pdf_masks_ci_and_hides_trace_from_non_top_roles(client):
    tec, sup = login(client, "tecnico"), login(client, "supervisor")
    exp = next(e for e in client.get("/api/expedientes", headers=tec).json() if e["family"]["code"] == "FAM-003")
    as_tec = client.get(f"/api/reports/expedientes/{exp['id']}/pdf", headers=tec)
    as_sup = client.get(f"/api/reports/expedientes/{exp['id']}/pdf", headers=sup)
    assert as_tec.status_code == as_sup.status_code == 200
    t_tec, t_sup = pdf_text(as_tec), pdf_text(as_sup)
    assert "Requisitos documentales" in t_tec and "FAM-003" in t_tec
    assert "Trazabilidad" not in t_tec and "Trazabilidad" in t_sup
    assert "8123457" not in t_tec + t_sup
    assert client.get("/api/reports/expedientes/999999/pdf", headers=tec).status_code == 404
    assert client.get(f"/api/reports/expedientes/{exp['id']}/pdf", headers=login(client, "familia3")).status_code == 403


# ------------------------------------------------ texto legible y usuario «anónimo» ----


def test_successful_login_and_register_are_attributed_to_the_person_not_anonymous(client):
    login(client, "auditor")
    client.post("/api/auth/register", json={"full_name": "Familia Atribuida Uno", "username": "atribuida1",
                                            "email": "atribuida1@prueba.com", "city": "La Paz", "password": "Clave2026ok"})
    sup = login(client, "supervisor")
    rows = client.get("/api/audit-log?categoria=http&limit=500", headers=sup).json()
    ok_login = [r for r in rows if r["path"] == "/api/auth/login" and r["status_code"] == 200]
    assert ok_login and all(r["username"] != "anonimo" and r["role"] for r in ok_login)
    assert any(r["username"] == "auditor" for r in ok_login)
    reg = next(r for r in rows if r["path"] == "/api/auth/register" and r["status_code"] == 201)
    assert reg["username"] == "atribuida1" and reg["role"] == "familia"


def test_truly_unauthenticated_rows_read_sin_sesion(client):
    client.post("/api/auth/login", data={"username": "tecnico", "password": "mala"})
    sup = login(client, "supervisor")
    rows = client.get("/api/audit-log?categoria=http&limit=500", headers=sup).json()
    failed = next(r for r in rows if r["path"] == "/api/auth/login" and r["status_code"] == 401)
    assert failed["username"] == "anonimo" and failed["actor"] == "Sin sesión"
    assert "incorrectos" in failed["descripcion"]


def test_log_rows_are_readable_spanish_not_codes(client):
    tec = login(client, "tecnico")
    exp = next(e for e in client.get("/api/expedientes", headers=tec).json() if e["family"]["code"] == "FAM-003")
    client.get(f"/api/expedientes/{exp['id']}", headers=tec)
    client.get("/api/reports/usuarios?formato=xlsx", headers=tec)  # 403
    sup = login(client, "supervisor")
    client.get("/api/reports/expedientes?formato=pdf", headers=sup)
    rows = client.get("/api/audit-log?limit=500", headers=sup).json()
    by = lambda **k: next(r for r in rows if all(r[a] == b for a, b in k.items()))  # noqa: E731

    ev = by(action="EXPEDIENTE_CONSULTADO", username="tecnico")
    assert ev["titulo"] == "Expediente consultado" and ev["descripcion"] == f"Abrió el expediente N.º {exp['id']}."
    http = by(path=f"/api/expedientes/{exp['id']}", username="tecnico")
    assert http["descripcion"] == f"Apertura del expediente N.º {exp['id']}: correcto."
    denied = by(action="ACCESO_DENEGADO", username="tecnico")
    assert "sin tener permiso" in denied["descripcion"]
    rep = by(action="REPORTE_EXPORTADO", username="supervisor")
    assert rep["descripcion"].startswith("Descargó el reporte de expedientes en PDF")
    # Ninguna descripción queda como «clave=valor» ni en MAYÚSCULAS_CON_GUION_BAJO.
    for r in rows:
        assert "=" not in r["descripcion"] and not r["titulo"].isupper(), r


def test_log_search_finds_rows_by_spanish_label(client):
    sup = login(client, "supervisor")
    found = client.get("/api/audit-log?q=Inicio de sesión&limit=500", headers=sup).json()
    actions = {r["action"] for r in found}
    assert "LOGIN" in actions  # encontrado por su etiqueta en español, aunque «Inicio de sesión» no esté en la base
    assert actions <= {"LOGIN", "BITACORA_CONSULTADA"}  # la propia búsqueda queda registrada con el texto buscado


def test_bitacora_report_has_readable_columns(client):
    ws = sheets(client.get("/api/reports/bitacora?formato=xlsx", headers=login(client, "supervisor")))["Bitácora"]
    header = [c.value for c in ws[1]]
    assert {"Qué hizo", "Descripción", "Código de acción", "Detalle técnico"} <= set(header)
    texts = {row[header.index("Descripción")].value for row in ws.iter_rows(min_row=2)}
    assert any("Ingresó al sistema" in t for t in texts if t)
    users = {row[header.index("Usuario")].value for row in ws.iter_rows(min_row=2)}
    assert "anonimo" not in users


# ------------------------------------------------------ validación de fechas (desde/hasta) ----


def _days(n):
    return (rp.now_local().date() + timedelta(days=n)).isoformat()


@pytest.mark.parametrize("path", [
    "/api/reports/expedientes?formato=xlsx", "/api/reports/expedientes?formato=pdf", "/api/reports/documentos?formato=xlsx",
    "/api/reports/vinculaciones?formato=xlsx", "/api/reports/intereses?formato=pdf", "/api/reports/bitacora?formato=xlsx",
    "/api/reports/general?formato=pdf", "/api/reports/general?formato=xlsx", "/api/audit-log", "/api/audit-log/resumen",
])
def test_future_and_reversed_dates_are_rejected_everywhere(client, path):
    sup = login(client, "supervisor")
    sep = "&" if "?" in path else "?"
    future = client.get(f"{path}{sep}hasta={_days(1)}", headers=sup)
    assert future.status_code == 422 and "todavía no ha llegado" in future.json()["detail"]
    assert client.get(f"{path}{sep}desde={_days(30)}", headers=sup).status_code == 422
    assert client.get(f"{path}{sep}desde={_days(-1)}&hasta={_days(-10)}", headers=sup).status_code == 422
    # El caso del usuario: «desde el 31 hasta el 14» del mismo mes.
    rev = client.get(f"{path}{sep}desde=2026-10-31&hasta=2026-10-14", headers=sup)
    assert rev.status_code == 422 and "no puede ser posterior" in rev.json()["detail"]


def test_valid_ranges_including_today_are_accepted(client):
    sup = login(client, "supervisor")
    assert client.get(f"/api/reports/expedientes?formato=xlsx&desde={_days(-30)}&hasta={_days(0)}", headers=sup).status_code == 200
    assert client.get(f"/api/reports/expedientes?formato=xlsx&desde={_days(0)}&hasta={_days(0)}", headers=sup).status_code == 200
    assert client.get(f"/api/audit-log?desde={_days(0)}&hasta={_days(0)}", headers=sup).status_code == 200
    assert client.get("/api/reports/expedientes?formato=xlsx&desde=2026-10-14&hasta=2026-10-31", headers=sup).status_code == 200


@pytest.mark.parametrize("bad", ["2026-11-31", "2026-02-30", "14/11/2026", "20261114", "ayer", "2026-13-01", "1999-12-31"])
def test_impossible_or_badly_formatted_dates_are_rejected_in_spanish(client, bad):
    r = client.get(f"/api/reports/expedientes?formato=xlsx&desde={bad}", headers=login(client, "tecnico"))
    assert r.status_code == 422 and isinstance(r.json()["detail"], str) and "fecha" in r.json()["detail"].lower()
