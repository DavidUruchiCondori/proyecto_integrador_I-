"""Verificación de documentos a través de la API (requiere FastAPI + base de datos de pruebas).

Usa documentos sintéticos de tools/make_samples.py. Opera sobre FAM-004 (expediente sembrado) y
no toca los expedientes que usan las pruebas de test_api.py para sus propias aserciones.
"""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tools import make_samples


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    out = tmp_path_factory.mktemp("api_samples")
    make_samples.build(out, date.today())
    return out


def login(client, username):
    r = client.post("/api/auth/login", data={"username": username, "password": "demo1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def sample(samples, name):
    return (samples / name).read_bytes()


def exp_of(client, headers, code):
    return next(e for e in client.get("/api/expedientes", headers=headers).json() if e["family"]["code"] == code)


def verify(client, headers, samples, name, doc_type):
    return client.post(
        "/api/documents/verify",
        data={"doc_type": doc_type},
        files={"file": (name, sample(samples, name), "application/octet-stream")},
        headers=headers,
    )


def upload(client, headers, samples, exp_id, name, doc_type):
    return client.post(
        f"/api/expedientes/{exp_id}/documents",
        data={"doc_type": doc_type},
        files={"file": (name, sample(samples, name), "application/octet-stream")},
        headers=headers,
    )


def requirement(detail, key):
    return next(r for r in detail["requirement_results"] if r["key"] == key)


def test_verify_reads_document_without_saving_it(client, samples):
    tec, sup = login(client, "tecnico"), login(client, "supervisor")
    exp = exp_of(client, tec, "FAM-004")
    before = len(client.get(f"/api/expedientes/{exp['id']}", headers=tec).json()["documents"])

    r = verify(client, tec, samples, "06_domicilio_valido.pdf", "certificado_domicilio")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "cumple" and body["detected_type"] == "certificado_domicilio"
    assert body["ocr"]["engine"] == "pdf-capa-texto" and "DOMICILIO" in body["ocr"]["text_preview"].upper()
    assert body["fields"]["fecha_documento"] and body["field_confidence"]["fecha_documento"] > 0.8
    assert len(body["sha256"]) == 64

    after = len(client.get(f"/api/expedientes/{exp['id']}", headers=tec).json()["documents"])
    assert after == before  # no se guardó nada
    log = client.get("/api/audit-log?limit=500", headers=sup).json()
    assert any(e["action"] == "DOCUMENTO_PREVERIFICADO" for e in log)


def test_verify_flags_wrong_expired_and_future_documents(client, samples):
    tec = login(client, "tecnico")
    wrong = verify(client, tec, samples, "11_domicilio_declarado_como_salud.pdf", "certificado_salud").json()
    assert wrong["status"] == "revisar" and any(c["code"] == "tipo_probable_otro" for c in wrong["checks"])
    assert wrong["detected_type"] == "certificado_domicilio"
    old = verify(client, tec, samples, "10_salud_vencido.pdf", "certificado_salud").json()
    assert any(c["code"] == "documento_vencido" for c in old["checks"])
    future = verify(client, tec, samples, "13_salud_fecha_futura.pdf", "certificado_salud").json()
    assert any(c["code"] == "fecha_futura" for c in future["checks"])


@pytest.mark.parametrize("name,doc_type,code", [
    ("20_ejecutable_disfrazado.pdf", "certificado_salud", 415),
    ("21_pdf_con_javascript.pdf", "certificado_salud", 422),
    ("22_imagen_corrupta.png", "cedula_identidad", 422),
    ("23_archivo_vacio.pdf", "certificado_salud", 422),
    ("24_formato_no_permitido.docx", "certificado_salud", 415),
])
def test_verify_and_upload_reject_bad_files(client, samples, name, doc_type, code):
    tec = login(client, "tecnico")
    assert verify(client, tec, samples, name, doc_type).status_code == code
    exp = exp_of(client, tec, "FAM-004")
    assert upload(client, tec, samples, exp["id"], name, doc_type).status_code == code


def test_binary_text_file_is_rejected(client):
    tec = login(client, "tecnico")
    r = client.post("/api/documents/verify", data={"doc_type": "certificado_salud"},
                    files={"file": ("a.txt", b"salud\x00\x01\x02", "text/plain")}, headers=tec)
    assert r.status_code == 415


def test_verify_permissions(client, samples):
    assert client.post("/api/documents/verify", data={"doc_type": "certificado_salud"},
                       files={"file": ("a.txt", b"x", "text/plain")}).status_code == 401
    assert verify(client, login(client, "auditor"), samples, "04_salud_valido.pdf", "certificado_salud").status_code == 403
    assert verify(client, login(client, "familia1"), samples, "04_salud_valido.pdf", "certificado_salud").status_code == 200
    assert verify(client, login(client, "tecnico"), samples, "04_salud_valido.pdf", "inventado").status_code == 422


def test_upload_stores_verification_snapshot_and_hash(client, samples):
    tec = login(client, "tecnico")
    exp = exp_of(client, tec, "FAM-004")
    detail = upload(client, tec, samples, exp["id"], "04_salud_valido.pdf", "certificado_salud").json()
    salud = requirement(detail, "certificado_salud")
    assert salud["status"] == "cumple" and salud["detected_type"] == "certificado_salud"
    doc = detail["documents"][0]
    assert doc["verification"]["detected_type"] == "certificado_salud"
    assert "fecha_documento" in doc["verification"]["field_confidence"]
    assert "sha256" not in doc  # la huella es interna


def test_same_file_under_two_types_is_flagged(client, samples):
    tec = login(client, "tecnico")
    exp = exp_of(client, tec, "FAM-004")
    upload(client, tec, samples, exp["id"], "04_salud_valido.pdf", "certificado_salud")
    detail = upload(client, tec, samples, exp["id"], "04_salud_valido.pdf", "certificado_domicilio").json()
    dom = requirement(detail, "certificado_domicilio")
    assert dom["status"] == "revisar"
    assert any(c["code"] == "archivo_repetido" for c in dom["checks"])


def test_file_reused_in_another_expediente_is_flagged_without_leaking(client, samples):
    tec, fam = login(client, "tecnico"), login(client, "familia1")
    exp4 = exp_of(client, tec, "FAM-004")
    upload(client, tec, samples, exp4["id"], "06_domicilio_valido.pdf", "certificado_domicilio")
    mine = exp_of(client, fam, "FAM-006")
    detail = upload(client, fam, samples, mine["id"], "06_domicilio_valido.pdf", "certificado_domicilio").json()
    dom = requirement(detail, "certificado_domicilio")
    assert dom["status"] == "revisar"
    msgs = " ".join(c["message"] for c in dom["checks"])
    assert any(c["code"] == "archivo_repetido_externo" for c in dom["checks"])
    assert "FAM-004" not in msgs and "Mamani" not in msgs and "Terrazas" not in msgs


def test_ci_mismatch_across_documents_via_api(client, samples):
    tec = login(client, "tecnico")
    exp = exp_of(client, tec, "FAM-004")
    upload(client, tec, samples, exp["id"], "01_cedula_valida.pdf", "cedula_identidad")
    detail = upload(client, tec, samples, exp["id"], "12_antecedentes_ci_distinta.pdf", "antecedentes_penales").json()
    antecedentes = requirement(detail, "antecedentes_penales")
    assert antecedentes["status"] == "revisar"
    assert any(c["code"] == "ci_inconsistente" for c in antecedentes["checks"])
    assert requirement(detail, "cedula_identidad")["status"] == "cumple"


def test_staff_cannot_open_second_expediente_for_same_family(client):
    tec = login(client, "tecnico")
    fam = next(f for f in client.get("/api/families", headers=tec).json() if f["code"] == "FAM-004")
    assert client.post("/api/expedientes", json={"family_id": fam["id"]}, headers=tec).status_code == 409
