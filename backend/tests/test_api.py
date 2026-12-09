import os
import tempfile

_tmp = tempfile.mkdtemp()
# conftest.py ya definió DATABASE_URL (SQLite temporal o TEST_DATABASE_URL); aquí solo se completan huecos.
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ.setdefault("UPLOAD_DIR", f"{_tmp}/uploads")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def login(client, username):
    r = client.post("/api/auth/login", data={"username": username, "password": "demo1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_requires_auth(client):
    assert client.get("/api/expedientes").status_code == 401


def test_bad_login(client):
    r = client.post("/api/auth/login", data={"username": "tecnico", "password": "mala"})
    assert r.status_code == 401


def test_roles(client):
    aud = login(client, "auditor")
    assert client.get("/api/expedientes", headers=aud).status_code == 200
    assert client.post("/api/expedientes", json={"family_id": 1}, headers=aud).status_code == 403
    # La bitácora es solo del rol más alto (supervisor): ni el auditor ni el técnico la ven.
    assert client.get("/api/audit-log", headers=aud).status_code == 403
    tec = login(client, "tecnico")
    assert client.get("/api/audit-log", headers=tec).status_code == 403
    assert client.get("/api/audit-log", headers=login(client, "supervisor")).status_code == 200


def test_seed_states(client):
    h = login(client, "tecnico")
    exps = client.get("/api/expedientes", headers=h).json()
    by_code = {e["family"]["code"]: e for e in exps}
    assert by_code["FAM-001"]["status"] == "validado"
    assert by_code["FAM-003"]["status"] == "auditado"
    assert by_code["FAM-006"]["status"] == "en_auditoria"
    assert by_code["FAM-007"]["status"] == "observado"


def test_full_flow_upload_rejap_validate(client):
    tec, sup = login(client, "tecnico"), login(client, "supervisor")
    fam = next(f for f in client.get("/api/families", headers=tec).json() if f["code"] == "FAM-008")
    exp = client.post("/api/expedientes", json={"family_id": fam["id"]}, headers=tec).json()
    assert exp["requirements"]["falta"] == 6

    docs = {
        "cedula_identidad": "CÉDULA DE IDENTIDAD\nC.I. 8123457\nEmitida 01/03/2024",
        "certificado_matrimonio": "CERTIFICADO DE MATRIMONIO 01/03/2020",
        "antecedentes_penales": "ANTECEDENTES PENALES REJAP\nEmisión: {d}",
        "certificado_salud": "CERTIFICADO DE SALUD médico\nFecha {d}",
        "informe_socioeconomico": "INFORME SOCIOECONÓMICO ingresos\nFecha {d}",
        "certificado_domicilio": "CERTIFICADO DE DOMICILIO\nFecha {d}",
    }
    from datetime import date, timedelta

    recent = (date.today() - timedelta(days=5)).strftime("%d/%m/%Y")
    for key, text in docs.items():
        r = client.post(
            f"/api/expedientes/{exp['id']}/documents",
            data={"doc_type": key},
            files={"file": (f"{key}.txt", text.format(d=recent).encode(), "text/plain")},
            headers=tec,
        )
        assert r.status_code == 200, r.text
        exp = r.json()
    assert exp["requirements"]["cumple"] == 6
    assert exp["status"] == "en_auditoria"  # falta REJAP

    # Validar antes de tiempo debe fallar
    assert client.post(f"/api/expedientes/{exp['id']}/validate", headers=sup).status_code == 409

    exp = client.post(f"/api/expedientes/{exp['id']}/rejap", headers=tec).json()
    assert exp["rejap_status"] == "sin_antecedentes"
    assert exp["status"] == "auditado"

    # Técnico no puede validar; supervisor sí
    assert client.post(f"/api/expedientes/{exp['id']}/validate", headers=tec).status_code == 403
    exp = client.post(f"/api/expedientes/{exp['id']}/validate", headers=sup).json()
    assert exp["status"] == "validado"


def test_expired_document_flagged(client):
    tec = login(client, "tecnico")
    fam = next(f for f in client.get("/api/families", headers=tec).json() if f["code"] == "FAM-006")
    exp = next(e for e in client.get("/api/expedientes", headers=tec).json() if e["family"]["id"] == fam["id"])
    r = client.post(
        f"/api/expedientes/{exp['id']}/documents",
        data={"doc_type": "certificado_salud"},
        files={"file": ("salud.txt", "CERTIFICADO DE SALUD médico\nFecha 01/01/2020".encode(), "text/plain")},
        headers=tec,
    ).json()
    salud = next(x for x in r["requirement_results"] if x["key"] == "certificado_salud")
    assert salud["status"] == "revisar"
    assert any("vencido" in i for i in salud["issues"])


def test_upload_validation(client):
    tec = login(client, "tecnico")
    exp = next(e for e in client.get("/api/expedientes", headers=tec).json() if e["family"]["code"] == "FAM-006")
    r = client.post(
        f"/api/expedientes/{exp['id']}/documents",
        data={"doc_type": "certificado_salud"},
        files={"file": ("virus.exe", b"MZ", "application/octet-stream")},
        headers=tec,
    )
    assert r.status_code == 415
    r = client.post(
        f"/api/expedientes/{exp['id']}/documents",
        data={"doc_type": "inventado"},
        files={"file": ("a.txt", b"hola", "text/plain")},
        headers=tec,
    )
    assert r.status_code == 422


def test_rejap_with_antecedentes_is_observado(client):
    tec = login(client, "tecnico")
    exp = next(e for e in client.get("/api/expedientes", headers=tec).json() if e["family"]["code"] == "FAM-007")
    assert exp["status"] == "observado" and exp["rejap_status"] == "con_antecedentes"


def test_matching_only_eligible_and_explained(client):
    h = login(client, "tecnico")
    children = client.get("/api/children", headers=h).json()
    child = next(c for c in children if c["code"] == "NNA-102")
    matches = client.get(f"/api/children/{child['id']}/matches", headers=h).json()
    assert matches, "debe haber candidatas"
    codes = {m["family_code"] for m in matches}
    assert "FAM-007" not in codes  # con antecedentes: nunca elegible
    assert "FAM-006" not in codes  # expediente incompleto
    for m in matches:
        assert 0 <= m["score"] <= 100
        assert len(m["factors"]) == 6
        assert abs(sum(f["weight"] for f in m["factors"]) - 1.0) < 1e-9


def test_matching_ranks_sensibly(client):
    h = login(client, "tecnico")
    child = next(c for c in client.get("/api/children", headers=h).json() if c["code"] == "NNA-101")  # 3 años, sin necesidades
    top = client.get(f"/api/children/{child['id']}/matches", headers=h).json()[0]
    assert top["score"] >= 90  # FAM-001 / FAM-008 (100) o FAM-004 (90)
    assert top["family_code"] in {"FAM-001", "FAM-004", "FAM-008"}


def test_human_decision_required_and_logged(client):
    tec, aud = login(client, "tecnico"), login(client, "auditor")
    child = next(c for c in client.get("/api/children", headers=tec).json() if c["code"] == "NNA-101")
    fam = next(f for f in client.get("/api/families", headers=tec).json() if f["code"] == "FAM-001")
    body = {"family_id": fam["id"], "child_id": child["id"], "decision": "validada", "note": "ok"}
    assert client.post("/api/matches/decision", json=body, headers=aud).status_code == 403
    assert client.post("/api/matches/decision", json=body, headers=tec).status_code == 201
    ineligible = next(f for f in client.get("/api/families", headers=tec).json() if f["code"] == "FAM-007")
    body["family_id"] = ineligible["id"]
    assert client.post("/api/matches/decision", json=body, headers=tec).status_code == 409


def test_metrics_and_audit_log(client):
    sup = login(client, "supervisor")
    m = client.get("/api/metrics", headers=sup).json()
    assert m["expedientes_total"] >= 7
    assert m["reduccion_pct"] is not None and m["reduccion_pct"] > 0
    log = client.get("/api/audit-log?limit=500", headers=sup).json()
    actions = {e["action"] for e in log}
    assert {"LOGIN", "DOCUMENTO_CARGADO", "REJAP_CONSULTADO", "EXPEDIENTE_VALIDADO"} <= actions
    # El número completo de cédula nunca debe quedar en el log
    assert not any("8123457" in e["detail"] for e in log)


# ---------------------------------------------------------------- rol familia ----


def test_public_requirements_without_login(client):
    r = client.get("/api/public/requirements")
    assert r.status_code == 200
    assert len(r.json()) == 6


def test_familia_scope_and_restrictions(client):
    fam, tec = login(client, "familia1"), login(client, "tecnico")

    # Solo ve su propio expediente y el resultado REJAP le queda reservado
    exps = client.get("/api/expedientes", headers=fam).json()
    assert len(exps) == 1 and exps[0]["family"]["code"] == "FAM-006"
    assert exps[0]["rejap_status"] == "reservado"

    # Recursos internos: prohibidos
    for path in ["/api/families", "/api/children", "/api/matches/decisions", "/api/metrics", "/api/audit-log"]:
        assert client.get(path, headers=fam).status_code == 403, path

    # Expediente ajeno: 404 (no se revela que existe), tanto al leer como al subir
    other = next(e for e in client.get("/api/expedientes", headers=tec).json() if e["family"]["code"] == "FAM-003")
    assert client.get(f"/api/expedientes/{other['id']}", headers=fam).status_code == 404
    up = client.post(
        f"/api/expedientes/{other['id']}/documents",
        data={"doc_type": "certificado_salud"},
        files={"file": ("a.txt", b"salud medico 01/01/2026", "text/plain")},
        headers=fam,
    )
    assert up.status_code == 404

    # No puede consultar REJAP ni validar
    mine = exps[0]
    assert client.post(f"/api/expedientes/{mine['id']}/rejap", headers=fam).status_code == 403
    assert client.post(f"/api/expedientes/{mine['id']}/validate", headers=fam).status_code == 403

    # Sí puede subir a su expediente, y la respuesta no revela datos REJAP
    r = client.post(
        f"/api/expedientes/{mine['id']}/documents",
        data={"doc_type": "certificado_domicilio"},
        files={"file": ("dom.txt", "CERTIFICADO DE DOMICILIO\nFecha 01/10/2026".encode(), "text/plain")},
        headers=fam,
    )
    assert r.status_code == 200
    assert r.json()["rejap_status"] == "reservado" and r.json()["rejap_reference"] is None
    assert r.json()["documents"][0]["uploaded_by"] == "familia1"


def test_familia_can_open_only_own_expediente(client):
    fam, tec = login(client, "familia2"), login(client, "tecnico")
    fams = {f["code"]: f for f in client.get("/api/families", headers=tec).json()}

    assert client.post("/api/expedientes", json={"family_id": fams["FAM-001"]["id"]}, headers=fam).status_code == 403
    created = client.post("/api/expedientes", json={"family_id": fams["FAM-009"]["id"]}, headers=fam)
    assert created.status_code == 201
    assert client.post("/api/expedientes", json={"family_id": fams["FAM-009"]["id"]}, headers=fam).status_code == 409

    # Lo que sube la familia no inicia el reloj de auditoría del personal
    up = client.post(
        f"/api/expedientes/{created.json()['id']}/documents",
        data={"doc_type": "certificado_matrimonio"},
        files={"file": ("m.txt", b"CERTIFICADO DE MATRIMONIO 01/03/2020", "text/plain")},
        headers=fam,
    )
    assert up.status_code == 200 and up.json()["audit_started_at"] is None


def test_auditor_is_read_only(client):
    aud, tec = login(client, "auditor"), login(client, "tecnico")
    exp = next(e for e in client.get("/api/expedientes", headers=tec).json() if e["family"]["code"] == "FAM-006")
    assert client.post(f"/api/expedientes/{exp['id']}/rejap", headers=aud).status_code == 403
    assert client.post(f"/api/expedientes/{exp['id']}/validate", headers=aud).status_code == 403
    r = client.post(
        f"/api/expedientes/{exp['id']}/documents",
        data={"doc_type": "certificado_salud"},
        files={"file": ("a.txt", b"x", "text/plain")},
        headers=aud,
    )
    assert r.status_code == 403


# ------------------------------------------------- perfiles para familias habilitadas ----


def test_profiles_locked_until_validated(client):
    for user in ("familia1", "familia2"):  # sin expediente validado
        h = login(client, user)
        assert client.get("/api/family/status", headers=h).json()["enabled"] is False
        assert client.get("/api/family/children", headers=h).status_code == 403
    # El personal usa sus propios endpoints, no el portal de familias
    tec = login(client, "tecnico")
    assert client.get("/api/family/children", headers=tec).status_code == 403


def test_validated_family_sees_limited_profiles(client):
    h = login(client, "familia3")
    assert client.get("/api/family/status", headers=h).json()["enabled"] is True
    profiles = client.get("/api/family/children", headers=h).json()
    assert len(profiles) >= 10
    assert any(p["age"] > 2 for p in profiles) and any(p["age"] <= 2 for p in profiles)
    # Solo campos no identificatorios: nada de datos internos de evaluación
    forbidden = {"needs_experienced_family", "needs_stability", "id", "embedding"}
    assert not forbidden & set(profiles[0].keys())
    assert all(len(p["alias"]) <= 8 for p in profiles)  # iniciales, no nombres
    assert any(p["fits_preferences"] for p in profiles)


def test_family_ai_ranking_and_preferences(client):
    """Mejora del filtro de niñas, niños y familias: la familia ya no filtra a mano.

    El backend entrega sus preferencias registradas (solo lectura, base de la
    selección simulada con IA) y los perfiles ya ordenados por compatibilidad
    explicable, con puntaje, razones y sugerencias.
    """
    fam, locked, tec = login(client, "familia3"), login(client, "familia1"), login(client, "tecnico")

    # Preferencias registradas de FAM-002 (semilla): solo lectura y solo suyas
    prefs = client.get("/api/family/preferences", headers=fam)
    assert prefs.status_code == 200
    assert prefs.json() == {
        "code": "FAM-002", "city": "Cochabamba", "pref_age_min": 4, "pref_age_max": 10,
        "accepts_siblings": True, "special_needs_openness": 1, "pref_gender": "any",
        "experience_years": 4, "home_stability": 2,
    }
    # Sin expediente validado no se ven, y el personal usa sus propios endpoints
    assert client.get("/api/family/preferences", headers=locked).status_code == 403
    assert client.get("/api/family/preferences", headers=tec).status_code == 403

    # Ranking explicable: viene ordenado de mayor a menor compatibilidad
    profiles = client.get("/api/family/children", headers=fam).json()
    scores = [p["match_score"] for p in profiles]
    assert scores and scores == sorted(scores, reverse=True)
    assert all(0 <= s <= 100 for s in scores)
    top = profiles[0]
    assert top["match_score"] == 100  # encaja en todo el perfil declarado de FAM-002
    assert top["suggested"] is True and top["fits_preferences"] is True
    assert len(top["match_reasons"]) == 3  # razones explicables: 3 factores principales
    assert all(p["suggested"] for p in profiles[:5])  # el top-5 del ranking siempre se sugiere

    # La mejora queda trazada en la bitácora con textos legibles (logtext.py)
    log = client.get("/api/audit-log?limit=500", headers=login(client, "supervisor")).json()
    event = next(e for e in log if e["action"] == "PERFILES_CONSULTADOS" and e["username"] == "familia3")
    assert f"{len(profiles)} perfiles" in event["descripcion"] and "sugirió" in event["descripcion"]
    prefs_http = next(e for e in log if e["path"] == "/api/family/preferences" and e["username"] == "familia3")
    assert prefs_http["titulo"] == "Consulta del perfil de preferencias (familia)"
    ranking_http = next(e for e in log if e["path"] == "/api/family/children" and e["username"] == "familia3")
    assert ranking_http["titulo"] == "Consulta de la selección asistida por IA (familia)"


def test_interest_flow_and_staff_visibility(client):
    fam, tec = login(client, "familia3"), login(client, "tecnico")
    code = "NNA-104"
    r = client.post(f"/api/family/children/{code}/interest", json={"note": "Nos encantaría conocerlo"}, headers=fam)
    assert r.status_code == 201
    assert client.post(f"/api/family/children/{code}/interest", json={}, headers=fam).status_code == 409
    assert client.post("/api/family/children/NNA-999/interest", json={}, headers=fam).status_code == 404
    mine = next(p for p in client.get("/api/family/children", headers=fam).json() if p["code"] == code)
    assert mine["interest_sent"] is True

    # El personal ve el interés; la familia no puede ver el listado interno
    interests = client.get("/api/interests", headers=tec).json()
    assert any(i["child_code"] == code and i["family_code"] == "FAM-002" for i in interests)
    assert client.get("/api/interests", headers=fam).status_code == 403
    # Manifestar interés no crea ninguna vinculación
    assert client.get("/api/matches/decisions", headers=tec).json() == [] or all(
        d["child_id"] != 4 or d["family_id"] != 2 for d in client.get("/api/matches/decisions", headers=tec).json()
    )
