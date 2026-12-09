"""Genera documentos SINTÉTICOS de ejemplo para probar la verificación (OCR + validaciones).

Uso:
    python -m tools.make_samples            # crea backend/samples/ con los archivos y manifest.json
    python -m tools.make_samples ruta/otra  # en otra carpeta

Cada caso declara en `manifest.json` qué se espera ("expect"): estado del requisito
(`cumple` / `revisar`), códigos de comprobación que deben aparecer, o el código HTTP
si el archivo debe ser rechazado al subirlo. Las pruebas automáticas usan el mismo manifiesto.

Requiere: reportlab y pillow (requirements-dev.txt). Nada de lo generado contiene datos reales.
"""
from __future__ import annotations

import io
import json
import random
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

CI_OK = "8123457"      # no termina en 9 ni 0 → el REJAP simulado responde «sin antecedentes»
CI_OTHER = "7654321"
NAME = "Maria Fernanda Quispe Mamani"
SPOUSE = "Jorge Luis Rojas Vargas"
FONT_CANDIDATES = [
    "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",  # Linux
    "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf",          # Windows
    "/Library/Fonts/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",  # macOS
]


def load_font(size: int):
    """Primera fuente TrueType disponible; si no hay ninguna, la fuente integrada de Pillow."""
    from PIL import ImageFont

    for candidate in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


@dataclass
class Sample:
    filename: str
    doc_type: str            # tipo que se DECLARA al subirlo
    description: str
    expect: dict = field(default_factory=dict)  # status | codes | http


def _fmt(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _long(d: date) -> str:
    months = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
              "septiembre", "octubre", "noviembre", "diciembre"]
    return f"{d.day} de {months[d.month - 1]} de {d.year}"


def document_lines(doc_type: str, issued: date, *, ci: str = CI_OK, expires: date | None = None,
                   long_date: bool = False) -> list[str]:
    when = _long(issued) if long_date else _fmt(issued)
    head = ["ESTADO PLURINACIONAL DE BOLIVIA"]
    if doc_type == "cedula_identidad":
        return head + ["SERVICIO GENERAL DE IDENTIFICACION PERSONAL", "", "CEDULA DE IDENTIDAD", "",
                       f"C.I. {ci} LP", f"Nombre: {NAME}", f"Emitida: {when}"] + (
                       [f"Vence: {_fmt(expires)}"] if expires else [])
    if doc_type == "certificado_matrimonio":
        return head + ["OFICIALIA DE REGISTRO CIVIL", "", "CERTIFICADO DE MATRIMONIO", "",
                       f"Contrayentes: {NAME} y {SPOUSE}", "Fecha de celebracion: 12/05/2016",
                       f"Fecha de emision: {when}"]
    if doc_type == "antecedentes_penales":
        return head + ["REGISTRO JUDICIAL DE ANTECEDENTES PENALES - REJAP", "",
                       "CERTIFICADO DE ANTECEDENTES PENALES", "", f"C.I. {ci}", f"Nombre: {NAME}",
                       "El titular no registra antecedentes penales.", f"Emision: {when}"]
    if doc_type == "certificado_salud":
        return head + ["CENTRO DE SALUD (DEMO)", "", "CERTIFICADO DE SALUD FISICA Y MENTAL", "",
                       f"Paciente: {NAME}", "Resultado: apto, evaluacion medica sin observaciones.",
                       f"Fecha: {when}"]
    if doc_type == "informe_socioeconomico":
        return head + ["TRABAJO SOCIAL (DEMO)", "", "INFORME SOCIOECONOMICO", "",
                       f"Familia: {NAME} y {SPOUSE}", "Ingresos mensuales estables declarados.",
                       f"Fecha: {when}"]
    if doc_type == "certificado_domicilio":
        return head + ["JUNTA VECINAL (DEMO)", "", "CERTIFICADO DE DOMICILIO", "",
                       f"Titular: {NAME}", "Residencia verificada en la ciudad de La Paz.",
                       f"Fecha: {when}"]
    raise ValueError(doc_type)


# ------------------------------------------------------------- renderizado ---


def pdf_bytes(lines: list[str], *, extra: bytes = b"") -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 780
    for i, line in enumerate(lines):
        c.setFont("Helvetica-Bold" if i in (0, 3) else "Helvetica", 15 if i in (0, 3) else 12)
        c.drawString(60, y, line)
        y -= 26
    c.showPage()
    c.save()
    return buf.getvalue() + extra


def page_image(lines: list[str], *, width: int = 1240, height: int = 1754):
    from PIL import Image, ImageDraw

    img = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(img)
    font = load_font(38)
    bold = load_font(46)
    y = 140
    for i, line in enumerate(lines):
        draw.text((100, y), line, font=bold if i in (0, 3) else font, fill=20)
        y += 78
    return img


def scan_effect(img, *, seed: int = 7, angle: float = 1.2, noise: int = 18):
    """Imita un escaneo: leve inclinación, ruido y fondo no totalmente blanco."""
    from PIL import Image, ImageChops

    rnd = random.Random(seed)
    rotated = img.rotate(angle + rnd.random() * 0.3, expand=False, fillcolor=245, resample=Image.BICUBIC)
    grain = Image.effect_noise(rotated.size, noise)
    return ImageChops.multiply(rotated, ImageChops.lighter(grain, Image.new("L", rotated.size, 215)))


def blurry(img):
    from PIL import Image, ImageFilter

    small = img.resize((img.width // 4, img.height // 4)).filter(ImageFilter.GaussianBlur(1.6))
    return small.resize((img.width // 2, img.height // 2))


def png_bytes(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def scanned_pdf_bytes(img) -> bytes:
    """PDF cuya página es solo una imagen (sin capa de texto): obliga a usar OCR."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawImage(ImageReader(img.convert("RGB")), 0, 0, width=A4[0], height=A4[1])
    c.showPage()
    c.save()
    return buf.getvalue()


# --------------------------------------------------------------- catálogo ----


def build(out_dir: Path, today: date | None = None) -> list[Sample]:
    """Escribe todos los ejemplos en `out_dir` y devuelve el catálogo."""
    today = today or date.today()
    out_dir.mkdir(parents=True, exist_ok=True)
    recent = today - timedelta(days=10)
    samples: list[Sample] = []

    def add(sample: Sample, data: bytes) -> None:
        (out_dir / sample.filename).write_bytes(data)
        samples.append(sample)

    # --- válidos (PDF digital) ---
    types = [
        ("01_cedula_valida.pdf", "cedula_identidad", "Cédula vigente (PDF digital)", dict(expires=today + timedelta(days=900))),
        ("02_matrimonio_valido.pdf", "certificado_matrimonio", "Certificado de matrimonio (PDF digital)", {}),
        ("03_antecedentes_valido.pdf", "antecedentes_penales", "Antecedentes penales emitidos hace 10 días", {}),
        ("04_salud_valido.pdf", "certificado_salud", "Certificado de salud vigente", {}),
        ("05_socioeconomico_valido.pdf", "informe_socioeconomico", "Informe socioeconómico vigente", {}),
        ("06_domicilio_valido.pdf", "certificado_domicilio", "Certificado de domicilio vigente", {}),
    ]
    for filename, doc_type, desc, kwargs in types:
        add(Sample(filename, doc_type, desc, {"status": "cumple"}),
            pdf_bytes(document_lines(doc_type, recent, **kwargs)))

    # --- válidos (imagen / escaneo: requieren OCR) ---
    cedula_img = page_image(document_lines("cedula_identidad", recent, expires=today + timedelta(days=900)))
    add(Sample("07_cedula_escaneo.png", "cedula_identidad", "Cédula escaneada (PNG con ruido e inclinación)",
               {"status": "cumple", "engine": "tesseract"}), png_bytes(scan_effect(cedula_img)))
    dom_img = page_image(document_lines("certificado_domicilio", recent))
    add(Sample("08_domicilio_pdf_escaneado.pdf", "certificado_domicilio", "PDF escaneado sin capa de texto (solo imagen)",
               {"status": "cumple", "engine": "tesseract"}), scanned_pdf_bytes(scan_effect(dom_img, seed=3)))
    add(Sample("09_domicilio_fecha_literal.pdf", "certificado_domicilio", "Fecha escrita «15 de octubre de 2026»",
               {"status": "cumple"}), pdf_bytes(document_lines("certificado_domicilio", recent, long_date=True)))

    # --- casos con observaciones (el sistema debe marcarlos «revisar») ---
    add(Sample("10_salud_vencido.pdf", "certificado_salud", "Certificado de salud de hace más de 2 años",
               {"status": "revisar", "codes": ["documento_vencido"]}),
        pdf_bytes(document_lines("certificado_salud", today - timedelta(days=800))))
    add(Sample("11_domicilio_declarado_como_salud.pdf", "certificado_salud",
               "Es un domicilio pero se sube como certificado de salud",
               {"status": "revisar", "codes": ["tipo_probable_otro"]}),
        pdf_bytes(document_lines("certificado_domicilio", recent)))
    add(Sample("12_antecedentes_ci_distinta.pdf", "antecedentes_penales",
               "Antecedentes con una CI distinta a la de la cédula (coherencia entre documentos)",
               {"status": "cumple", "ci": CI_OTHER, "cross_check": "ci_inconsistente"}),
        pdf_bytes(document_lines("antecedentes_penales", recent, ci=CI_OTHER)))
    add(Sample("13_salud_fecha_futura.pdf", "certificado_salud", "Fecha de emisión posterior a hoy",
               {"status": "revisar", "codes": ["fecha_futura"]}),
        pdf_bytes(document_lines("certificado_salud", today + timedelta(days=45))))
    add(Sample("14_cedula_caducada.pdf", "cedula_identidad", "Cédula cuya fecha de vencimiento ya pasó",
               {"status": "revisar", "codes": ["documento_caducado"]}),
        pdf_bytes(document_lines("cedula_identidad", today - timedelta(days=2500), expires=today - timedelta(days=120))))
    add(Sample("15_cedula_borrosa.png", "cedula_identidad", "Foto borrosa y de baja resolución",
               {"status": "revisar", "any_codes": ["confianza_baja", "campo_baja_confianza", "ci_no_detectada", "sin_texto"]}),
        png_bytes(blurry(cedula_img)))
    from PIL import Image

    add(Sample("16_pdf_sin_texto.pdf", "certificado_salud", "Página en blanco: no hay nada que leer",
               {"status": "revisar", "codes": ["sin_texto"]}),
        scanned_pdf_bytes(Image.new("L", (800, 1100), 255)))
    add(Sample("17_cedula_sin_numero.pdf", "cedula_identidad", "Cédula donde no aparece el número",
               {"status": "revisar", "codes": ["ci_no_detectada"]}),
        pdf_bytes(["ESTADO PLURINACIONAL DE BOLIVIA", "", "", "CEDULA DE IDENTIDAD", "", f"Nombre: {NAME}", f"Emitida: {_fmt(recent)}"]))

    # --- archivos que deben RECHAZARSE al subir ---
    add(Sample("20_ejecutable_disfrazado.pdf", "certificado_salud", "Un .exe renombrado a .pdf", {"http": 415}),
        b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64)
    add(Sample("21_pdf_con_javascript.pdf", "certificado_salud", "PDF con JavaScript embebido", {"http": 422}),
        pdf_bytes(document_lines("certificado_salud", recent), extra=b"\n1 0 obj << /S /JavaScript /JS (app.alert(1)) >> endobj\n"))
    add(Sample("22_imagen_corrupta.png", "cedula_identidad", "Cabecera PNG válida y datos truncados", {"http": 422}),
        b"\x89PNG\r\n\x1a\n" + b"\x00" * 40)
    add(Sample("23_archivo_vacio.pdf", "certificado_salud", "Archivo de 0 bytes", {"http": 422}), b"")
    add(Sample("24_formato_no_permitido.docx", "certificado_salud", "Extensión no permitida", {"http": 415}), b"PK\x03\x04docx")
    add(Sample("25_mas_de_10mb.pdf", "certificado_salud", "Supera el límite de 10 MB", {"http": 413}),
        pdf_bytes(["x"]) + b"0" * (10 * 1024 * 1024 + 10))

    return samples


def write_manifest(out_dir: Path, samples: list[Sample]) -> None:
    manifest = [
        {"file": s.filename, "declared_type": s.doc_type, "description": s.description, "expect": s.expect}
        for s in samples
    ]
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "samples"
    items = build(target)
    # El archivo de 10 MB no hace falta guardarlo en la carpeta de ejemplos.
    big = target / "25_mas_de_10mb.pdf"
    if big.exists():
        big.unlink()
    items = [s for s in items if s.filename != "25_mas_de_10mb.pdf"]
    write_manifest(target, items)
    print(f"{len(items)} documentos de ejemplo en {target}")
