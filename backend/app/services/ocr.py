"""Procesamiento documental (Document AI / OCR) con patrón puerto-adaptador.

El resto del sistema solo conoce `extract_document_text`. Cada motor es un
adaptador intercambiable, en este orden de preferencia:

1. Google Document AI (opcional, apagado por defecto; ver `Settings.docai_*`).
2. Texto plano (.txt / .md).
3. Capa de texto de PDFs digitales.
4. Tesseract para imágenes y para PDFs escaneados (se rasterizan con pypdfium2).

Si un motor falla o no encuentra texto, se prueba el siguiente. Así, activar o
desactivar Document AI no toca routers ni reglas de negocio.
"""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

MAX_PDF_PAGES_OCR = 5  # un PDF escaneado de más páginas se lee solo parcialmente
OCR_RENDER_SCALE = 2.0  # ~144 dpi: buen equilibrio entre precisión y velocidad


@dataclass
class OcrResult:
    text: str
    confidence: float  # 0..1
    engine: str
    # Campos que el propio motor ya entiende (Document AI): nombre canónico -> (valor, confianza).
    entities: dict[str, tuple[str, float]] = field(default_factory=dict)
    pages: int = 1


class OcrEngine(Protocol):
    name: str

    def supports(self, path: Path) -> bool: ...

    def extract(self, path: Path) -> OcrResult | None: ...


class PlainTextEngine:
    name = "texto-plano"

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() in {".txt", ".md"}

    def extract(self, path: Path) -> OcrResult | None:
        text = path.read_text(encoding="utf-8", errors="ignore").strip()
        return OcrResult(text, 0.98, self.name) if text else None


class PdfTextLayerEngine:
    """Lee la capa de texto de PDFs digitales (no escaneados)."""

    name = "pdf-capa-texto"

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() == ".pdf"

    def extract(self, path: Path) -> OcrResult | None:
        from pypdf import PdfReader

        try:
            reader = PdfReader(str(path))
            if reader.is_encrypted:
                return None
            text = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
            pages = len(reader.pages)
        except Exception:
            return None
        return OcrResult(text, 0.93, self.name, pages=pages) if text else None


_TESSERACT_LANG: str | None = None


def _tesseract_lang(preferred: str = "spa+eng") -> str:
    """Elige idiomas realmente instalados (evita fallar si falta `spa`)."""
    global _TESSERACT_LANG
    if _TESSERACT_LANG is None:
        import pytesseract

        installed = set(pytesseract.get_languages(config=""))
        wanted = [lang for lang in preferred.split("+") if lang in installed]
        _TESSERACT_LANG = "+".join(wanted) if wanted else ("eng" if "eng" in installed else "")
    return _TESSERACT_LANG


def _ocr_image(image: Any, preferred_lang: str = "spa+eng") -> tuple[str, float] | None:
    """OCR de una imagen PIL → (texto, confianza 0..1). None si no hay texto legible."""
    import pytesseract
    from PIL import ImageOps

    image = ImageOps.exif_transpose(image).convert("L")
    if image.width < 1000:  # fotos/escaneos pequeños: ampliar mejora mucho la lectura
        factor = 1000 / image.width
        image = image.resize((int(image.width * factor), int(image.height * factor)))
    image = ImageOps.autocontrast(image)
    lang = _tesseract_lang(preferred_lang)
    data = pytesseract.image_to_data(
        image, lang=lang or None, config="--psm 6", output_type=pytesseract.Output.DICT
    )
    words, confs, lines = [], [], {}
    for i, word in enumerate(data["text"]):
        conf = float(data["conf"][i])
        if not word.strip() or conf < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(word)
        words.append(word)
        confs.append(conf)
    if not words:
        return None
    text = "\n".join(" ".join(ws) for ws in lines.values())
    return text, sum(confs) / len(confs) / 100


class TesseractEngine:
    """OCR real para imágenes y PDFs escaneados. Opcional: requiere pytesseract + Tesseract."""

    name = "tesseract"
    IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}

    def __init__(self, languages: str = "spa+eng") -> None:
        self.languages = languages

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() in self.IMAGE_SUFFIXES | {".pdf"}

    def _pages(self, path: Path):
        from PIL import Image

        if path.suffix.lower() == ".pdf":
            import pypdfium2 as pdfium

            pdf = pdfium.PdfDocument(str(path))
            try:
                for index in range(min(len(pdf), MAX_PDF_PAGES_OCR)):
                    yield pdf[index].render(scale=OCR_RENDER_SCALE).to_pil()
            finally:
                pdf.close()
        else:
            with Image.open(path) as img:
                yield img.copy()

    def extract(self, path: Path) -> OcrResult | None:
        try:
            import pytesseract  # noqa: F401
            from PIL import Image  # noqa: F401
        except ImportError:
            return None
        texts, confs = [], []
        try:
            for page in self._pages(path):
                got = _ocr_image(page, self.languages)
                if got:
                    texts.append(got[0])
                    confs.append(got[1])
        except Exception:
            return None
        if not texts:
            return None
        return OcrResult("\n".join(texts), sum(confs) / len(confs), self.name, pages=len(texts))


# ----------------------------------------------------------- Document AI ----

# Nombres de entidad habituales (procesadores de identidad / extractores) → campo canónico.
# Con un Custom Extractor se pueden nombrar las entidades directamente con el nombre canónico.
ENTITY_ALIASES = {
    "numero_ci": "numero_ci",
    "document_id": "numero_ci",
    "id_number": "numero_ci",
    "fecha_documento": "fecha_documento",
    "issue_date": "fecha_documento",
    "fecha_emision": "fecha_documento",
    "fecha_vencimiento": "fecha_vencimiento",
    "expiration_date": "fecha_vencimiento",
    "expiry_date": "fecha_vencimiento",
    "nombre": "nombre",
    "full_name": "nombre",
}


def _entity_value(entity: dict) -> str:
    normalized = entity.get("normalizedValue") or {}
    if normalized.get("text"):
        return str(normalized["text"])
    return str(entity.get("mentionText", "")).strip()


class DocumentAiEngine:
    """Adaptador de Google Document AI por REST (sin dependencias pesadas).

    Solo participa si está configurado. Cualquier error (red, credenciales, cuota)
    devuelve None y el sistema continúa con los motores locales.
    """

    name = "document-ai"
    MIME = {
        ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg", ".tif": "image/tiff", ".tiff": "image/tiff", ".bmp": "image/bmp",
    }

    def __init__(self, cfg: Any, timeout: float = 60.0) -> None:
        self.cfg = cfg
        self.timeout = timeout

    def configured(self) -> bool:
        c = self.cfg
        return bool(c.docai_enabled and c.docai_project_id and c.docai_processor_id)

    def supports(self, path: Path) -> bool:
        return self.configured() and path.suffix.lower() in self.MIME

    def _token(self) -> str | None:
        if self.cfg.docai_access_token:
            return self.cfg.docai_access_token
        try:
            import google.auth
            import google.auth.transport.requests

            creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            creds.refresh(google.auth.transport.requests.Request())
            return creds.token
        except Exception:
            return None

    def _url(self) -> str:
        c = self.cfg
        base = c.docai_endpoint or f"https://{c.docai_location}-documentai.googleapis.com"
        processor = f"projects/{c.docai_project_id}/locations/{c.docai_location}/processors/{c.docai_processor_id}"
        return f"{base}/v1/{processor}:process"

    def extract(self, path: Path) -> OcrResult | None:
        token = self._token()
        if not token:
            return None
        body = json.dumps({
            "rawDocument": {
                "content": base64.b64encode(path.read_bytes()).decode(),
                "mimeType": self.MIME[path.suffix.lower()],
            }
        }).encode()
        request = urllib.request.Request(
            self._url(), data=body, method="POST",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                document = json.loads(response.read()).get("document", {})
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return None
        return self.parse(document)

    def parse(self, document: dict) -> OcrResult | None:
        text = (document.get("text") or "").strip()
        if not text:
            return None
        page_confs = [
            p["layout"]["confidence"]
            for p in document.get("pages", [])
            if isinstance(p.get("layout"), dict) and "confidence" in p["layout"]
        ]
        confidence = sum(page_confs) / len(page_confs) if page_confs else 0.9
        entities: dict[str, tuple[str, float]] = {}
        for entity in document.get("entities", []):
            canonical = ENTITY_ALIASES.get(str(entity.get("type", "")).lower().replace(" ", "_").replace("-", "_"))
            value = _entity_value(entity)
            if canonical and value:
                conf = float(entity.get("confidence", confidence))
                if canonical not in entities or conf > entities[canonical][1]:
                    entities[canonical] = (value, conf)
        return OcrResult(text, confidence, self.name, entities, pages=max(1, len(document.get("pages", []))))


# ------------------------------------------------------------- fachada -----


def default_engines() -> list[OcrEngine]:
    """Cadena de motores según la configuración actual."""
    from app.core.config import settings

    return [
        DocumentAiEngine(settings),
        PlainTextEngine(),
        PdfTextLayerEngine(),
        TesseractEngine(settings.ocr_languages),
    ]


def extract_document_text(path: Path, engines: list[OcrEngine] | None = None) -> OcrResult:
    """Prueba cada motor compatible y devuelve el primer resultado con texto."""
    for engine in engines if engines is not None else default_engines():
        if engine.supports(path):
            result = engine.extract(path)
            if result:
                return result
    return OcrResult("", 0.0, "ninguno", pages=0)
