"""Validaciones y verificación de documentos (lógica pura: sin base de datos ni HTTP).

Tres capas, de la más barata a la más inteligente:

1. `validate_file`      — ¿el archivo es seguro y es lo que dice ser? (firma, tamaño, contenido activo)
2. `analyze_text`       — ¿qué documento parece ser y qué campos contiene? (con confianza por campo)
3. `cross_check`        — ¿los documentos del expediente son coherentes entre sí? (misma CI)

Todo resultado es un APOYO: la plataforma marca, el personal técnico decide.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Iterable, Mapping

# ----------------------------------------------------------- niveles -------

ERROR, WARN, INFO = "error", "warn", "info"


@dataclass(frozen=True)
class Check:
    code: str
    level: str  # error | warn | info
    message: str

    def as_dict(self) -> dict:
        return asdict(self)


def blocking(checks: Iterable[Check]) -> list[Check]:
    """Checks que impiden marcar el requisito como «cumple» sin revisión humana."""
    return [c for c in checks if c.level in (ERROR, WARN)]


# ------------------------------------------------------ validación archivo ----


class FileRejected(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


ALLOWED_EXTENSIONS = {".txt", ".md", ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000  # evita «bombas de descompresión»

_MAGIC: dict[str, tuple[bytes, ...]] = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".tif": (b"II*\x00", b"MM\x00*"),
    ".tiff": (b"II*\x00", b"MM\x00*"),
    ".bmp": (b"BM",),
}
_PDF_ACTIVE_CONTENT = re.compile(rb"/(JavaScript|JS|Launch|EmbeddedFile|OpenAction)\b")


@dataclass
class FileInfo:
    sha256: str
    size: int
    suffix: str
    kind: str  # pdf | imagen | texto


def validate_file(filename: str, content: bytes) -> FileInfo:
    """Valida un archivo subido. Lanza `FileRejected` con el código HTTP apropiado."""
    suffix = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if suffix not in ALLOWED_EXTENSIONS:
        raise FileRejected(415, f"Formato no permitido ({suffix or 'sin extensión'}). Usa PDF, JPG o PNG")
    if not content:
        raise FileRejected(422, "El archivo está vacío")
    if len(content) > MAX_UPLOAD_BYTES:
        raise FileRejected(413, "El archivo supera los 10 MB")

    if suffix in _MAGIC:
        if not any(content.startswith(sig) for sig in _MAGIC[suffix]):
            raise FileRejected(415, "El contenido no corresponde a la extensión del archivo")
        _validate_image(content)
        kind = "imagen"
    elif suffix == ".pdf":
        if b"%PDF-" not in content[:1024]:
            raise FileRejected(415, "El contenido no corresponde a un PDF válido")
        if _PDF_ACTIVE_CONTENT.search(content):
            raise FileRejected(422, "El PDF contiene contenido activo (scripts o adjuntos) y no se acepta")
        kind = "pdf"
    else:  # .txt / .md
        if b"\x00" in content[:4096]:
            raise FileRejected(415, "El archivo de texto contiene datos binarios")
        kind = "texto"

    return FileInfo(hashlib.sha256(content).hexdigest(), len(content), suffix, kind)


def _validate_image(content: bytes) -> None:
    try:
        import io

        from PIL import Image
    except ImportError:  # sin Pillow solo se valida la firma
        return
    try:
        with Image.open(io.BytesIO(content)) as img:
            width, height = img.size
            if width * height > MAX_IMAGE_PIXELS:
                raise FileRejected(422, "La imagen es demasiado grande (más de 40 megapíxeles)")
            img.verify()
    except FileRejected:
        raise
    except Exception:
        raise FileRejected(422, "La imagen está dañada o no se puede leer") from None


# ------------------------------------------------------------ utilidades ----


def normalize(text: str) -> str:
    """Minúsculas y sin tildes (ñ→n), para comparar sin depender de la ortografía del OCR."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn").lower()


_MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}

_NUM_DATE = r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})"
_TXT_DATE = r"(\d{1,2})\s+de\s+([a-z]+)\s+(?:de|del)\s+(\d{4})"
_ISSUE_LABEL = r"(?:emisi[oó]n|emitid[oa]|expedid[oa]|expedici[oó]n|fecha(?:\s+de\s+(?:emisi[oó]n|expedici[oó]n))?)"
_EXPIRY_LABEL = r"(?:vence|vencimiento|v[aá]lid[oa]\s+hasta|expira|fecha\s+de\s+vencimiento)"


def _valid_date(day: int, month: int, year: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _dates_after(label: str, text: str) -> list[date]:
    out: list[date] = []
    for m in re.finditer(label + r"[^\d\n]{0,25}?" + _NUM_DATE, text, re.I):
        d = _valid_date(int(m[1]), int(m[2]), int(m[3]))
        if d:
            out.append(d)
    norm = normalize(text)
    for m in re.finditer(label + r"[^\d\n]{0,25}?" + _TXT_DATE, norm, re.I):
        month = _MONTHS.get(m[2])
        d = _valid_date(int(m[1]), month, int(m[3])) if month else None
        if d:
            out.append(d)
    return out


def _all_dates(text: str) -> list[date]:
    out = [d for m in re.finditer(_NUM_DATE, text) if (d := _valid_date(int(m[1]), int(m[2]), int(m[3])))]
    for m in re.finditer(_TXT_DATE, normalize(text)):
        month = _MONTHS.get(m[2])
        if month and (d := _valid_date(int(m[1]), month, int(m[3]))):
            out.append(d)
    return out


# --------------------------------------------------------------- campos ----

# La «I» de «C.I.» suele leerse como «l», «1» o «|» en escaneos: se toleran esas confusiones del OCR.
CI_PATTERN = re.compile(
    r"(?:\bC\.?\s?[Il1|]\.?|\bc[eé]dula(?:\s+de\s+identidad)?(?:\s+n[uú]mero|\s+n[º°o]\.?)?)"
    r"[\s:Nº°.\-]*?(\d{6,9})\b",
    re.IGNORECASE,
)
NAME_PATTERN = re.compile(
    r"(?:nombre(?:\s+completo)?|paciente|titular|contrayentes?|familia|solicitante)\s*[:\-]\s*([^\n]{3,80})",
    re.IGNORECASE,
)

LABELLED_CONF = 0.95  # el valor aparece junto a su etiqueta («C.I.», «Fecha:»…)
UNLABELLED_CONF = 0.70  # se infiere sin etiqueta: conviene que una persona lo confirme


def find_ci_number(text: str) -> str | None:
    match = CI_PATTERN.search(text)
    return match.group(1) if match else None


def find_dates(text: str) -> list[tuple[int, int, int]]:
    """Fechas válidas del texto como tuplas (día, mes, año) — compatibilidad con código anterior."""
    return [(d.day, d.month, d.year) for d in _all_dates(text)]


@dataclass
class Analysis:
    detected_type: str | None
    type_scores: dict[str, float]
    fields: dict[str, str]
    field_confidence: dict[str, float]

    def as_dict(self) -> dict:
        return asdict(self)


def score_types(text: str, signals: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]]) -> dict[str, float]:
    """Puntaje por tipo de documento. `signals[tipo] = (frases_de_título, palabras_clave)`.

    Una frase de título vale 3 si aparece en el encabezado (primeros ~400 caracteres)
    y 2 si aparece más abajo; cada palabra clave suma 1 (máx. 2).
    """
    norm = normalize(text)
    head = norm[:400]
    scores: dict[str, float] = {}
    for doc_type, (titles, keywords) in signals.items():
        score = 0.0
        for title in titles:
            t = normalize(title)
            if t in head:
                score += 3
            elif t in norm:
                score += 2
        score += min(2, sum(1 for k in keywords if normalize(k) in norm))
        scores[doc_type] = score
    return scores


def analyze_text(
    text: str,
    signals: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]],
    ocr_confidence: float,
    entities: Mapping[str, tuple[str, float]] | None = None,
) -> Analysis:
    """Clasifica el documento y extrae campos con su confianza (0..1)."""
    scores = score_types(text, signals)
    best = max(scores, key=scores.get) if scores else None
    detected = best if best is not None and scores[best] >= 2 else None

    fields: dict[str, str] = {}
    conf: dict[str, float] = {}

    ci = find_ci_number(text)
    if ci:
        fields["numero_ci"] = ci
        conf["numero_ci"] = min(ocr_confidence, LABELLED_CONF)

    issue = _dates_after(_ISSUE_LABEL, text)
    expiry = _dates_after(_EXPIRY_LABEL, text)
    issue = [d for d in issue if d not in expiry]  # «Fecha de vencimiento» también contiene «fecha»
    if issue:
        chosen, base = max(issue), LABELLED_CONF
    else:
        loose = [d for d in _all_dates(text) if d not in expiry]
        chosen, base = (max(loose), UNLABELLED_CONF) if loose else (None, 0.0)
    if chosen:
        fields["fecha_documento"] = chosen.isoformat()
        conf["fecha_documento"] = min(ocr_confidence, base)
    if expiry:
        fields["fecha_vencimiento"] = max(expiry).isoformat()
        conf["fecha_vencimiento"] = min(ocr_confidence, LABELLED_CONF)

    name = NAME_PATTERN.search(text)
    if name:
        clean = re.sub(r"\(.*?\)", "", name[1]).strip(" .,-:;")
        if len(clean) >= 3:
            fields["nombre"] = clean
            conf["nombre"] = min(ocr_confidence, LABELLED_CONF)

    # Lo que Document AI ya extrajo con su propia confianza tiene prioridad si es mayor.
    for key, (value, c) in (entities or {}).items():
        if key not in fields or c > conf.get(key, 0.0):
            fields[key] = value
            conf[key] = c
    if "fecha_documento" in fields:
        fields["fecha_documento"] = _to_iso(fields["fecha_documento"]) or fields["fecha_documento"]
    if "fecha_vencimiento" in fields:
        fields["fecha_vencimiento"] = _to_iso(fields["fecha_vencimiento"]) or fields["fecha_vencimiento"]

    return Analysis(detected, scores, fields, {k: round(v, 2) for k, v in conf.items()})


def _to_iso(value: str) -> str | None:
    """Acepta AAAA-MM-DD o DD/MM/AAAA; devuelve ISO o None si no es una fecha válida."""
    value = value.strip()
    if m := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value):
        d = _valid_date(int(m[3]), int(m[2]), int(m[1]))
    elif m := re.fullmatch(_NUM_DATE, value):
        d = _valid_date(int(m[1]), int(m[2]), int(m[3]))
    else:
        return None
    return d.isoformat() if d else None


def parse_iso(value: str | None) -> date | None:
    if not value:
        return None
    iso = _to_iso(value)
    return date.fromisoformat(iso) if iso else None


# ------------------------------------------------------- consistencia ----


def cross_check(fields_by_type: Mapping[str, Mapping[str, str]], reference_type: str = "cedula_identidad") -> dict[str, list[Check]]:
    """Coherencia entre documentos del expediente. Devuelve checks por tipo de documento.

    Hoy: el número de CI debe ser el mismo en todos los documentos que lo contienen.
    La referencia es la cédula; si no está cargada, manda la mayoría (y un empate marca a todos).
    """
    out: dict[str, list[Check]] = {}
    cis = {t: f["numero_ci"] for t, f in fields_by_type.items() if f.get("numero_ci")}
    if len(set(cis.values())) <= 1:
        return out
    if reference_type in cis:
        reference = cis[reference_type]
    else:
        counts: dict[str, int] = {}
        for v in cis.values():
            counts[v] = counts.get(v, 0) + 1
        top = max(counts.values())
        winners = [v for v, n in counts.items() if n == top]
        reference = winners[0] if len(winners) == 1 else None
    for doc_type, ci in cis.items():
        if reference is None or ci != reference:
            detail = f"la cédula ({reference})" if reference_type in cis else f"los demás documentos ({reference})" if reference else "otro documento del expediente"
            out.setdefault(doc_type, []).append(
                Check("ci_inconsistente", ERROR, f"El número de CI detectado ({ci}) no coincide con {detail}")
            )
    return out
