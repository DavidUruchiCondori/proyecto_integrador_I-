"""Checklist de requisitos documentales del expediente de adopción.

IMPORTANTE: la lista, las palabras clave y las vigencias son una CONFIGURACIÓN
de demostración. Deben contrastarse con el texto vigente de la Ley N.° 548 y la
normativa interna del SEDEGES antes de usarse en producción. La plataforma
solo automatiza la verificación; la validez legal la decide el personal técnico.

La guía de obtención (GUIDES, en app/services/guides.py: institución, oficina,
requisitos y costo de cada documento) es información de referencia enfocada en
La Paz, Bolivia; también debe confirmarse con la institución emisora antes de un
uso real.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Iterable

from app.services.guides import GUIDES, GuideInfo
from app.services.verification import (
    ERROR,
    INFO,
    WARN,
    Analysis,
    Check,
    analyze_text,
    blocking,
    cross_check,
    normalize,
    parse_iso,
    score_types,
)

if TYPE_CHECKING:  # solo para anotaciones: este módulo no depende de la base de datos
    from app.db.models import Document

MIN_CONFIDENCE = 0.60  # confianza global de lectura por debajo de la cual se exige revisión
FIELD_MIN_CONFIDENCE = 0.75  # confianza mínima de un campo requerido
CI_VALID_LENGTHS = range(6, 9)  # CI boliviana: 6 a 8 dígitos


@dataclass(frozen=True)
class Requirement:
    key: str
    label: str
    keywords: tuple[str, ...]  # debe aparecer al menos una (sin distinguir tildes/mayúsculas)
    needs_ci: bool = False
    validity_days: int | None = None  # None = no caduca
    title_phrases: tuple[str, ...] = ()  # frases que identifican el tipo (clasificador)
    guide: GuideInfo | None = None  # dónde y cómo obtener el documento (orientación)

    @property
    def required_fields(self) -> tuple[str, ...]:
        fields: list[str] = []
        if self.needs_ci:
            fields.append("numero_ci")
        if self.validity_days is not None:
            fields.append("fecha_documento")
        return tuple(fields)

    def guide_dict(self) -> dict | None:
        """Guía de obtención serializable (o None si el requisito no tiene)."""
        return self.guide.as_dict() if self.guide else None


REQUIREMENTS: tuple[Requirement, ...] = (
    Requirement("cedula_identidad", "Cédula de identidad", ("cedula", "identidad"), needs_ci=True,
                title_phrases=("cedula de identidad",), guide=GUIDES.get("cedula_identidad")),
    Requirement("certificado_matrimonio", "Certificado de matrimonio o unión libre",
                ("matrimonio", "union libre", "union estable"),
                title_phrases=("certificado de matrimonio", "union libre", "union estable"),
                guide=GUIDES.get("certificado_matrimonio")),
    Requirement("antecedentes_penales", "Certificado de antecedentes penales (REJAP)",
                ("antecedentes penales", "rejap"), validity_days=90,
                title_phrases=("antecedentes penales", "registro judicial de antecedentes"),
                guide=GUIDES.get("antecedentes_penales")),
    Requirement("certificado_salud", "Certificado de salud física y mental", ("salud", "medico"), validity_days=180,
                title_phrases=("certificado de salud", "salud fisica y mental", "certificado medico"),
                guide=GUIDES.get("certificado_salud")),
    Requirement("informe_socioeconomico", "Informe socioeconómico", ("socioeconomico", "ingresos"), validity_days=365,
                title_phrases=("informe socioeconomico", "estudio socioeconomico"),
                guide=GUIDES.get("informe_socioeconomico")),
    Requirement("certificado_domicilio", "Certificado de domicilio (vivienda)",
                ("domicilio", "residencia", "vivienda"), validity_days=180,
                title_phrases=("certificado de domicilio", "certificado de residencia", "certificado de vivienda"),
                guide=GUIDES.get("certificado_domicilio")),
)

REQUIREMENT_BY_KEY = {r.key: r for r in REQUIREMENTS}
SIGNALS = {r.key: (r.title_phrases, r.keywords) for r in REQUIREMENTS}


def _normalize(text: str) -> str:  # compatibilidad con código anterior
    return normalize(text)


@dataclass
class RequirementResult:
    key: str
    label: str
    status: str  # cumple | revisar | falta
    issues: list[str] = field(default_factory=list)
    document_id: int | None = None
    confidence: float | None = None
    fields: dict = field(default_factory=dict)
    checks: list[dict] = field(default_factory=list)
    detected_type: str | None = None


def analyze_document(text: str, ocr_confidence: float, entities: dict | None = None) -> Analysis:
    """Clasifica y extrae campos de un texto ya leído (punto de entrada único para subida y pruebas)."""
    return analyze_text(text, SIGNALS, ocr_confidence, entities)


def extract_fields(requirement: Requirement, text: str) -> dict:
    """Campos planos del documento (compatibilidad con el sembrado de datos)."""
    return analyze_document(text, 0.98).fields


# ---------------------------------------------------------------- reglas ----


def document_checks(
    requirement: Requirement, doc: Any, today: date, field_min: float = FIELD_MIN_CONFIDENCE
) -> list[Check]:
    """Todas las comprobaciones de UN documento frente a UN requisito."""
    checks: list[Check] = []
    text = normalize(doc.extracted_text or "")
    fields: dict = doc.extracted_fields or {}
    verification: dict = getattr(doc, "verification", None) or {}

    if not text:
        return [Check("sin_texto", ERROR, "No se pudo extraer texto: revisión manual necesaria")]

    # 1. ¿Es el tipo de documento que se declaró?
    scores = score_types(doc.extracted_text, SIGNALS)
    declared_score = scores.get(requirement.key, 0)
    best = max(scores, key=scores.get)
    keyword_ok = any(normalize(k) in text for k in requirement.keywords)
    if not keyword_ok:
        checks.append(Check("tipo_no_coincide", ERROR, "El contenido no parece corresponder al tipo de documento indicado"))
    if best != requirement.key and scores[best] >= 3 and scores[best] > declared_score:
        other = REQUIREMENT_BY_KEY[best].label
        checks.append(Check("tipo_probable_otro", ERROR, f"Parece ser «{other}», no «{requirement.label}»"))

    # 2. Campos requeridos presentes y bien formados.
    if requirement.needs_ci:
        ci = fields.get("numero_ci")
        if not ci:
            checks.append(Check("ci_no_detectada", ERROR, "No se detectó el número de cédula"))
        elif len(str(ci)) not in CI_VALID_LENGTHS:
            checks.append(Check("ci_formato", WARN, f"El número de CI ({ci}) tiene un formato inusual: verificar"))

    # 3. Confianza de lectura (global y por campo).
    if doc.confidence < MIN_CONFIDENCE:
        checks.append(Check("confianza_baja", WARN, f"Confianza de lectura baja ({doc.confidence:.0%})"))
    for name, conf in (verification.get("field_confidence") or {}).items():
        if name in requirement.required_fields and conf < field_min:
            label = {"numero_ci": "número de CI", "fecha_documento": "fecha de emisión"}.get(name, name)
            checks.append(Check("campo_baja_confianza", WARN, f"El {label} se leyó con baja confianza ({conf:.0%}): confirmar manualmente"))

    # 4. Fechas: no futura, vigente y no vencida.
    issued = parse_iso(fields.get("fecha_documento"))
    if issued and issued > today:
        checks.append(Check("fecha_futura", ERROR, f"La fecha de emisión ({issued.isoformat()}) es posterior a hoy"))
    elif requirement.validity_days is not None:
        if issued:
            age_days = (today - issued).days
            if age_days > requirement.validity_days:
                checks.append(Check(
                    "documento_vencido", ERROR,
                    f"Documento posiblemente vencido ({age_days} días; vigencia de referencia {requirement.validity_days})",
                ))
        else:
            checks.append(Check("fecha_no_detectada", WARN, "No se detectó la fecha de emisión para verificar vigencia"))
    expires = parse_iso(fields.get("fecha_vencimiento"))
    if expires and expires < today:
        checks.append(Check("documento_caducado", ERROR, f"El documento venció el {expires.isoformat()}"))

    # 5. Comprobaciones registradas al subir (p. ej. archivo repetido).
    seen = {c.code for c in checks}
    for raw in verification.get("checks") or []:
        if raw.get("code") not in seen:
            checks.append(Check(raw["code"], raw.get("level", WARN), raw["message"]))
    return checks


def evaluate_requirement(
    requirement: Requirement,
    documents: Iterable[Any],
    today: date | None = None,
    extra_checks: list[Check] | None = None,
) -> RequirementResult:
    today = today or date.today()
    docs = [d for d in documents if d.doc_type == requirement.key]
    if not docs:
        return RequirementResult(requirement.key, requirement.label, "falta", ["Documento no cargado"])

    doc = max(docs, key=lambda d: d.uploaded_at)
    checks = document_checks(requirement, doc, today) + list(extra_checks or [])
    problems = blocking(checks)
    verification = getattr(doc, "verification", None) or {}
    return RequirementResult(
        requirement.key,
        requirement.label,
        "revisar" if problems else "cumple",
        issues=[c.message for c in problems],
        document_id=doc.id,
        confidence=doc.confidence,
        fields=doc.extracted_fields or {},
        checks=[c.as_dict() for c in checks if c.level in (ERROR, WARN, INFO)],
        detected_type=verification.get("detected_type"),
    )


def evaluate_expediente(documents: Iterable[Any], today: date | None = None) -> list[RequirementResult]:
    documents = list(documents)
    latest: dict[str, Any] = {}
    for d in documents:
        if d.doc_type not in latest or d.uploaded_at > latest[d.doc_type].uploaded_at:
            latest[d.doc_type] = d
    cross = cross_check({t: (d.extracted_fields or {}) for t, d in latest.items()})
    return [evaluate_requirement(r, documents, today, cross.get(r.key)) for r in REQUIREMENTS]


def summarize(results: list[RequirementResult]) -> dict:
    total = len(results)
    ok = sum(1 for r in results if r.status == "cumple")
    return {
        "total": total,
        "cumple": ok,
        "revisar": sum(1 for r in results if r.status == "revisar"),
        "falta": sum(1 for r in results if r.status == "falta"),
        "progress": round(ok / total, 2) if total else 0.0,
        "complete": ok == total,
    }
