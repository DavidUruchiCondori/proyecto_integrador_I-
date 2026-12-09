"""Matching familia-menor: apoyo a la decisión, nunca decisión automática.

Dos capas:

1. Similitud vectorial de perfiles (pgvector): cada familia y cada menor se
   representa como un vector en el mismo espacio de 5 dimensiones. En PostgreSQL
   la búsqueda de candidatas usa el operador de distancia L2 de pgvector; en
   SQLite (desarrollo) se calcula en Python con el mismo resultado.
2. Compatibilidad explicable: puntaje 0-100 por factores con pesos y reglas
   direccionales (que una familia tenga MÁS capacidad que la necesidad del niño
   no penaliza, mientras que menos sí). Cada factor se muestra al profesional.

En producción el vector podría enriquecerse con embeddings de texto de los
informes psicosociales (p. ej. sentence-transformers multilingüe); aquí se usa
un vector estructurado e interpretable porque la demo trabaja con datos
sintéticos y debe poder explicarse sin cajas negras.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import EMBEDDING_DIM, Child, Expediente, Family

WEIGHTS = {
    "edad": 0.25,
    "hermanos": 0.20,
    "necesidades": 0.20,
    "experiencia": 0.15,
    "estabilidad": 0.10,
    "genero": 0.10,
}
ALERT_THRESHOLD = 0.5


# ------------------------------------------------------------- vectores ----


def family_vector(f: Family) -> list[float]:
    midpoint = (f.pref_age_min + f.pref_age_max) / 2
    return [
        midpoint / 18,
        1.0 if f.accepts_siblings else 0.0,
        f.special_needs_openness / 2,
        min(f.experience_years, 5) / 5,
        f.home_stability / 2,
    ]


def child_vector(c: Child) -> list[float]:
    return [
        c.age / 18,
        1.0 if c.has_sibling_group else 0.0,
        c.special_needs_level / 2,
        c.needs_experienced_family / 2,
        c.needs_stability / 2,
    ]


def vector_similarity(a: list[float], b: list[float]) -> float:
    """1 - distancia L2 normalizada (misma métrica que `<->` de pgvector)."""
    dist = math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))
    return max(0.0, 1.0 - dist / math.sqrt(EMBEDDING_DIM))


def refresh_embeddings(db: Session) -> None:
    for f in db.scalars(select(Family)):
        f.embedding = family_vector(f)
    for c in db.scalars(select(Child)):
        c.embedding = child_vector(c)
    db.commit()


# ------------------------------------------------------ compatibilidad -----


@dataclass
class Factor:
    key: str
    label: str
    score: float  # 0..1
    weight: float
    detail: str


@dataclass
class MatchResult:
    family_id: int
    family_code: str
    family_name: str
    city: str
    score: float  # 0..100
    profile_similarity: float  # 0..100 (vectorial)
    factors: list[Factor] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)
    requires_review: bool = False


def _age_factor(f: Family, c: Child) -> Factor:
    if f.pref_age_min <= c.age <= f.pref_age_max:
        return Factor("edad", "Rango de edad", 1.0, WEIGHTS["edad"],
                      f"{c.age} años dentro del rango preferido ({f.pref_age_min}-{f.pref_age_max})")
    gap = f.pref_age_min - c.age if c.age < f.pref_age_min else c.age - f.pref_age_max
    score = max(0.0, 1 - gap / 6)
    return Factor("edad", "Rango de edad", score, WEIGHTS["edad"],
                  f"{c.age} años, a {gap} año(s) del rango preferido ({f.pref_age_min}-{f.pref_age_max})")


def _siblings_factor(f: Family, c: Child) -> Factor:
    if not c.has_sibling_group:
        return Factor("hermanos", "Grupo de hermanos", 1.0, WEIGHTS["hermanos"], "No integra grupo de hermanos")
    if f.accepts_siblings:
        return Factor("hermanos", "Grupo de hermanos", 1.0, WEIGHTS["hermanos"], "Integra grupo de hermanos y la familia lo acepta")
    return Factor("hermanos", "Grupo de hermanos", 0.0, WEIGHTS["hermanos"], "Integra grupo de hermanos y la familia no lo acepta")


def _needs_factor(f: Family, c: Child) -> Factor:
    gap = c.special_needs_level - f.special_needs_openness
    if gap <= 0:
        detail = "Sin necesidades especiales" if c.special_needs_level == 0 else "La familia declara apertura suficiente"
        return Factor("necesidades", "Necesidades especiales", 1.0, WEIGHTS["necesidades"], detail)
    return Factor("necesidades", "Necesidades especiales", max(0.0, 1 - 0.5 * gap), WEIGHTS["necesidades"],
                  "Necesidad del menor superior a la apertura declarada por la familia")


def _experience_factor(f: Family, c: Child) -> Factor:
    need = c.needs_experienced_family
    if need == 0:
        return Factor("experiencia", "Experiencia en crianza", 1.0, WEIGHTS["experiencia"], "No se requiere experiencia previa")
    target = 3 if need == 1 else 5
    score = min(1.0, f.experience_years / target)
    return Factor("experiencia", "Experiencia en crianza", score, WEIGHTS["experiencia"],
                  f"Se recomienda ~{target} años; la familia declara {f.experience_years}")


def _stability_factor(f: Family, c: Child) -> Factor:
    gap = c.needs_stability - f.home_stability
    score = 1.0 if gap <= 0 else max(0.0, 1 - 0.5 * gap)
    detail = "Estabilidad del hogar acorde a lo requerido" if gap <= 0 else "Se requiere mayor estabilidad que la reportada"
    return Factor("estabilidad", "Estabilidad del hogar", score, WEIGHTS["estabilidad"], detail)


def _gender_factor(f: Family, c: Child) -> Factor:
    if f.pref_gender == "any" or f.pref_gender == c.gender:
        return Factor("genero", "Preferencia de género", 1.0, WEIGHTS["genero"], "Sin conflicto con la preferencia declarada")
    return Factor("genero", "Preferencia de género", 0.0, WEIGHTS["genero"], "La familia declaró otra preferencia")


def evaluate_match(f: Family, c: Child) -> MatchResult:
    factors = [
        _age_factor(f, c),
        _siblings_factor(f, c),
        _needs_factor(f, c),
        _experience_factor(f, c),
        _stability_factor(f, c),
        _gender_factor(f, c),
    ]
    score = 100 * sum(x.score * x.weight for x in factors)
    alerts = [f"{x.label}: {x.detail}" for x in factors if x.score < ALERT_THRESHOLD]
    fv, cv = f.embedding or family_vector(f), c.embedding or child_vector(c)
    return MatchResult(
        family_id=f.id,
        family_code=f.code,
        family_name=f.display_name,
        city=f.city,
        score=round(score, 1),
        profile_similarity=round(100 * vector_similarity(fv, cv), 1),
        factors=factors,
        alerts=alerts,
        requires_review=bool(alerts),
    )


# --------------------------------------------------------- candidatas ------


def eligible_family_ids():
    """IDs de familias con expediente auditado/validado y REJAP sin antecedentes."""
    return select(Expediente.family_id).where(
        Expediente.status.in_(("auditado", "validado")),
        Expediente.rejap_status == "sin_antecedentes",
    )


def eligible_families_query():
    return select(Family).where(Family.id.in_(eligible_family_ids()))


def candidate_families(db: Session, child: Child, limit: int = 50) -> list[Family]:
    query = eligible_families_query()
    if db.get_bind().dialect.name == "postgresql" and child.embedding is not None:
        # Búsqueda vectorial en la base (pgvector, distancia L2 con el operador <->).
        stmt = query.order_by(Family.embedding.op("<->")(child.embedding)).limit(limit)
        return list(db.scalars(stmt))
    families = list(db.scalars(query))
    cv = child.embedding or child_vector(child)
    families.sort(key=lambda fam: -vector_similarity(fam.embedding or family_vector(fam), cv))
    return families[:limit]


def rank_for_child(db: Session, child: Child, limit: int = 10) -> list[MatchResult]:
    results = [evaluate_match(f, child) for f in candidate_families(db, child)]
    results.sort(key=lambda r: (r.requires_review, -r.score))
    return results[:limit]
