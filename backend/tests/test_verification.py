"""Pruebas de la verificación de documentos: lógica pura + OCR real, sin base de datos.

Se ejecutan con `pytest tests/test_verification.py` y no necesitan FastAPI ni PostgreSQL.
Los documentos se generan al vuelo con tools/make_samples.py (fechas relativas a hoy).
"""
import json
import shutil
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.db.migrate import migration_statements
from app.services import ocr as ocr_mod
from app.services.ocr import DocumentAiEngine, PdfTextLayerEngine, PlainTextEngine, TesseractEngine, extract_document_text
from app.services.requirements import (
    REQUIREMENT_BY_KEY,
    analyze_document,
    evaluate_expediente,
    evaluate_requirement,
    summarize,
)
from app.services.verification import FileRejected, cross_check, validate_file
from tools import make_samples

TODAY = date.today()
HAS_TESSERACT = shutil.which("tesseract") is not None
ENGINES = [PlainTextEngine(), PdfTextLayerEngine(), TesseractEngine("spa+eng")]


@pytest.fixture(scope="session")
def samples_dir(tmp_path_factory):
    out = tmp_path_factory.mktemp("samples")
    catalog = make_samples.build(out, TODAY)
    return out, {s.filename: s for s in catalog}


def run(path: Path, declared: str, extra_checks=None):
    """Mismo recorrido que la API: OCR → análisis → evaluación del requisito."""
    ocr = extract_document_text(path, ENGINES)
    analysis = analyze_document(ocr.text, ocr.confidence, ocr.entities)
    doc = SimpleNamespace(
        id=1, doc_type=declared, uploaded_at=TODAY, extracted_text=ocr.text,
        extracted_fields=analysis.fields, confidence=ocr.confidence,
        verification={"field_confidence": analysis.field_confidence, "detected_type": analysis.detected_type},
    )
    return ocr, analysis, evaluate_requirement(REQUIREMENT_BY_KEY[declared], [doc], TODAY, extra_checks)


# ---------------------------------------------------- catálogo completo ----


def _catalog_names():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        return sorted(s.filename for s in make_samples.build(Path(tmp), TODAY))


@pytest.mark.parametrize("name", _catalog_names())
def test_sample_matches_expectation(samples_dir, name):
    out, catalog = samples_dir
    sample = catalog[name]
    content = (out / name).read_bytes()
    expect = sample.expect

    if "http" in expect:  # debe rechazarse al subir
        with pytest.raises(FileRejected) as err:
            validate_file(name, content)
        assert err.value.status == expect["http"], err.value.message
        return

    if name.endswith((".png", ".pdf")) and expect.get("engine") == "tesseract" and not HAS_TESSERACT:
        pytest.skip("Tesseract no instalado")

    validate_file(name, content)  # los archivos válidos pasan la validación de subida
    ocr, analysis, result = run(out / name, sample.doc_type)
    codes = {c["code"] for c in result.checks}
    context = f"{name}: estado={result.status} códigos={codes} texto={ocr.text[:200]!r}"

    if "engine" in expect:
        assert ocr.engine == expect["engine"], context
    if "cross_check" not in expect:
        assert result.status == expect["status"], context
    assert set(expect.get("codes", [])) <= codes, context
    if "any_codes" in expect:
        assert codes & set(expect["any_codes"]), context


# ------------------------------------------------------------ expediente ----


def _doc(path, doc_type):
    ocr, analysis, _ = run(path, doc_type)
    return SimpleNamespace(
        id=hash(doc_type) % 1000, doc_type=doc_type, uploaded_at=TODAY, extracted_text=ocr.text,
        extracted_fields=analysis.fields, confidence=ocr.confidence,
        verification={"field_confidence": analysis.field_confidence},
    )


def test_full_valid_expediente_is_complete(samples_dir):
    out, _ = samples_dir
    files = {
        "cedula_identidad": "01_cedula_valida.pdf", "certificado_matrimonio": "02_matrimonio_valido.pdf",
        "antecedentes_penales": "03_antecedentes_valido.pdf", "certificado_salud": "04_salud_valido.pdf",
        "informe_socioeconomico": "05_socioeconomico_valido.pdf", "certificado_domicilio": "06_domicilio_valido.pdf",
    }
    results = evaluate_expediente([_doc(out / f, t) for t, f in files.items()], TODAY)
    assert summarize(results)["complete"], [(r.key, r.issues) for r in results if r.status != "cumple"]


def test_ci_mismatch_between_documents_is_flagged(samples_dir):
    out, _ = samples_dir
    docs = [_doc(out / "01_cedula_valida.pdf", "cedula_identidad"),
            _doc(out / "12_antecedentes_ci_distinta.pdf", "antecedentes_penales")]
    by_key = {r.key: r for r in evaluate_expediente(docs, TODAY)}
    assert by_key["antecedentes_penales"].status == "revisar"
    assert any(c["code"] == "ci_inconsistente" for c in by_key["antecedentes_penales"].checks)
    assert by_key["cedula_identidad"].status == "cumple"  # la cédula es la referencia


def test_cross_check_without_reference_uses_majority():
    fields = {"a": {"numero_ci": "111111"}, "b": {"numero_ci": "111111"}, "c": {"numero_ci": "222222"}}
    flagged = cross_check(fields)
    assert set(flagged) == {"c"}
    tie = cross_check({"a": {"numero_ci": "111111"}, "b": {"numero_ci": "222222"}})
    assert set(tie) == {"a", "b"}


def test_missing_requirements_are_reported():
    results = evaluate_expediente([], TODAY)
    assert all(r.status == "falta" for r in results) and summarize(results)["progress"] == 0


# --------------------------------------------------------------- análisis ----


def test_analysis_extracts_fields_with_confidence():
    a = analyze_document("CEDULA DE IDENTIDAD\nC.I. 8123457 LP\nNombre: Ana Perez (sintético)\nEmitida: 05/03/2025\nVence: 05/03/2030", 0.9)
    assert a.fields["numero_ci"] == "8123457"
    assert a.fields["fecha_documento"] == "2025-03-05"
    assert a.fields["fecha_vencimiento"] == "2030-03-05"
    assert a.fields["nombre"] == "Ana Perez"
    assert a.field_confidence["numero_ci"] == 0.9  # limitado por la confianza del OCR
    assert a.detected_type == "cedula_identidad"


def test_unlabelled_date_gets_lower_confidence():
    a = analyze_document("CERTIFICADO DE SALUD medico 01/03/2025", 0.98)
    assert a.fields["fecha_documento"] == "2025-03-01"
    assert a.field_confidence["fecha_documento"] == 0.70


def test_text_dates_and_invalid_dates():
    a = analyze_document("CERTIFICADO DE DOMICILIO\nFecha: 15 de octubre de 2026", 0.95)
    assert a.fields["fecha_documento"] == "2026-10-15"
    b = analyze_document("CERTIFICADO DE DOMICILIO\nFecha: 31/02/2026", 0.95)
    assert "fecha_documento" not in b.fields  # 31 de febrero no existe


def test_low_field_confidence_is_flagged_for_required_fields():
    text = "CERTIFICADO DE SALUD medico\nFecha: 01/03/2026"
    doc = SimpleNamespace(
        id=1, doc_type="certificado_salud", uploaded_at=TODAY, extracted_text=text,
        extracted_fields={"fecha_documento": (TODAY - timedelta(days=5)).isoformat()}, confidence=0.9,
        verification={"field_confidence": {"fecha_documento": 0.5}},
    )
    result = evaluate_requirement(REQUIREMENT_BY_KEY["certificado_salud"], [doc], TODAY)
    assert result.status == "revisar" and any(c["code"] == "campo_baja_confianza" for c in result.checks)


def test_upload_time_checks_block_compliance():
    doc = SimpleNamespace(
        id=1, doc_type="certificado_domicilio", uploaded_at=TODAY, confidence=0.95,
        extracted_text="CERTIFICADO DE DOMICILIO residencia", extracted_fields={"fecha_documento": TODAY.isoformat()},
        verification={"checks": [{"code": "archivo_repetido_externo", "level": "warn", "message": "repetido"}]},
    )
    result = evaluate_requirement(REQUIREMENT_BY_KEY["certificado_domicilio"], [doc], TODAY)
    assert result.status == "revisar" and "repetido" in result.issues


def test_old_documents_age_out_over_time():
    """La vigencia se evalúa contra la fecha actual, no la de subida."""
    doc = SimpleNamespace(
        id=1, doc_type="antecedentes_penales", uploaded_at=TODAY, confidence=0.95,
        extracted_text="CERTIFICADO DE ANTECEDENTES PENALES REJAP", extracted_fields={"fecha_documento": TODAY.isoformat()},
        verification={},
    )
    req = REQUIREMENT_BY_KEY["antecedentes_penales"]
    assert evaluate_requirement(req, [doc], TODAY).status == "cumple"
    assert evaluate_requirement(req, [doc], TODAY + timedelta(days=91)).status == "revisar"


# ---------------------------------------------------- validación de archivo ----


def test_duplicate_content_has_stable_hash():
    a = validate_file("a.txt", b"hola")
    assert a.sha256 == validate_file("otro.txt", b"hola").sha256 != validate_file("a.txt", b"hola!").sha256


def test_extension_is_case_insensitive_and_magic_checked():
    with pytest.raises(FileRejected) as err:
        validate_file("FOTO.PNG", b"%PDF-1.4 no soy png")
    assert err.value.status == 415


# --------------------------------------------------------- Document AI ----


class _FakeDocAi(BaseHTTPRequestHandler):
    received: list = []
    mode = "ok"

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _FakeDocAi.received.append((self.path, self.headers.get("Authorization"), json.loads(body)))
        if _FakeDocAi.mode == "error":
            self.send_response(500)
            self.end_headers()
            return
        payload = {"document": {
            "text": "CEDULA DE IDENTIDAD\nC.I. 8123457\nEmitida: 01/03/2026",
            "pages": [{"layout": {"confidence": 0.97}}, {"layout": {"confidence": 0.95}}],
            "entities": [
                {"type": "Document_ID", "mentionText": "8123457", "confidence": 0.99},
                {"type": "expiration_date", "mentionText": "x", "normalizedValue": {"text": "2031-03-01"}, "confidence": 0.9},
                {"type": "algo_irrelevante", "mentionText": "zzz", "confidence": 1.0},
            ],
        }}
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # silencio
        pass


@pytest.fixture()
def docai_server():
    server = HTTPServer(("127.0.0.1", 0), _FakeDocAi)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _FakeDocAi.received, _FakeDocAi.mode = [], "ok"
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def _cfg(endpoint, **over):
    base = dict(docai_enabled=True, docai_project_id="p", docai_location="us", docai_processor_id="proc",
                docai_access_token="tok", docai_endpoint=endpoint)
    return SimpleNamespace(**{**base, **over})


def test_document_ai_engine_parses_text_confidence_and_entities(docai_server, tmp_path):
    img = tmp_path / "c.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")
    result = DocumentAiEngine(_cfg(docai_server)).extract(img)
    assert result.engine == "document-ai" and result.pages == 2
    assert result.confidence == pytest.approx(0.96)
    assert result.entities == {"numero_ci": ("8123457", 0.99), "fecha_vencimiento": ("2031-03-01", 0.9)}
    path, auth, body = _FakeDocAi.received[0]
    assert path == "/v1/projects/p/locations/us/processors/proc:process" and auth == "Bearer tok"
    assert body["rawDocument"]["mimeType"] == "image/png"
    # Las entidades del motor se integran al análisis con su propia confianza
    a = analyze_document(result.text, result.confidence, result.entities)
    assert a.field_confidence["numero_ci"] == 0.99 and a.fields["fecha_vencimiento"] == "2031-03-01"


def test_document_ai_failure_falls_back_to_local_engines(docai_server, tmp_path):
    _FakeDocAi.mode = "error"
    pdf = tmp_path / "salud.pdf"
    pdf.write_bytes(make_samples.pdf_bytes(make_samples.document_lines("certificado_salud", TODAY)))
    result = extract_document_text(pdf, [DocumentAiEngine(_cfg(docai_server)), PdfTextLayerEngine()])
    assert result.engine == "pdf-capa-texto" and "SALUD" in result.text.upper()
    assert len(_FakeDocAi.received) == 1  # sí lo intentó primero


def test_document_ai_is_off_unless_fully_configured(tmp_path):
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    assert not DocumentAiEngine(_cfg("", docai_enabled=False)).supports(pdf)
    assert not DocumentAiEngine(_cfg("", docai_processor_id="")).supports(pdf)
    assert DocumentAiEngine(_cfg("")).supports(pdf)


def test_no_text_anywhere_returns_empty_result(tmp_path):
    f = tmp_path / "vacio.txt"
    f.write_text("   ")
    r = extract_document_text(f, ENGINES)
    assert r.text == "" and r.engine == "ninguno" and r.confidence == 0


# ------------------------------------------------------------- migración ----


def test_migration_only_adds_missing_columns():
    old = {"documents": {"id", "expediente_id", "doc_type"}, "users": {"id"}}
    sql = migration_statements(old)
    assert "ALTER TABLE documents ADD COLUMN sha256 VARCHAR(64)" in sql
    assert "ALTER TABLE documents ADD COLUMN verification JSON" in sql
    new = {"documents": {"id", "expediente_id", "sha256", "verification"}}
    assert not [s for s in migration_statements(new) if s.startswith("ALTER")]
    assert migration_statements({"sessions": {"id"}}) == []  # tablas desconocidas/ausentes: las crea create_all
    users = migration_statements({"users": {"id", "username"}})
    assert "ALTER TABLE users ADD COLUMN email VARCHAR(254)" in users
