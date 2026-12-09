"""Portal de familias: selección asistida por IA de niñas, niños y adolescentes en espera.

Reglas de privacidad y de diseño:
- Solo familias con expediente VALIDADO (cumplieron todos los requisitos y un supervisor lo validó).
- La familia NO filtra perfiles como si fueran productos de un catálogo: la plataforma
  SIMULA una selección con IA que depende del perfil registrado de la familia postulante
  (preferencias de edad, hermanos, necesidades, género, experiencia, estabilidad).
- El orden y el puntaje son EXPLICABLES (ver services/matching.py) y son solo una
  sugerencia: manifestar interés no vincula, el equipo técnico evalúa y decide.
- Vista limitada: iniciales, edad, rasgos generales. Sin nombres, fotos reales ni datos de su situación legal.
- Cada consulta queda en el registro de accesos.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import log_event, require_roles
from app.db.models import Child, Expediente, Family, InterestExpression, Role, User
from app.db.session import get_db
from app.schemas import ChildProfileOut, FamilyAccessOut, FamilyPreferencesOut, InterestIn
from app.services.matching import evaluate_match

router = APIRouter(prefix="/api/family", tags=["familia"])

only_family = require_roles(Role.familia)

LOCKED_REASON = "Los perfiles se habilitan cuando el equipo técnico valida tu expediente."
SUGGESTED_MIN_SCORE = 70.0  # puntaje mínimo (0-100) para sugerir sin importar la posición
SUGGESTED_TOP = 5  # siempre se sugieren los primeros N del ranking


def _is_enabled(db: Session, user: User) -> bool:
    if user.family_id is None:
        return False
    return db.scalar(
        select(Expediente.id).where(Expediente.family_id == user.family_id, Expediente.status == "validado")
    ) is not None


def _require_enabled(db: Session, user: User) -> Family:
    if not _is_enabled(db, user):
        log_event(db, user, "ACCESO_DENEGADO", "perfiles de niñas/niños sin expediente validado")
        raise HTTPException(status_code=403, detail=LOCKED_REASON)
    return db.get(Family, user.family_id)


def _fits(fam: Family, c: Child) -> bool:
    return (
        fam.pref_age_min <= c.age <= fam.pref_age_max
        and (not c.has_sibling_group or fam.accepts_siblings)
        and c.special_needs_level <= fam.special_needs_openness
        and fam.pref_gender in ("any", c.gender)
    )


@router.get("/status", response_model=FamilyAccessOut)
def access_status(db: Session = Depends(get_db), user: User = Depends(only_family)):
    enabled = _is_enabled(db, user)
    return FamilyAccessOut(enabled=enabled, reason="" if enabled else LOCKED_REASON)


@router.get("/preferences", response_model=FamilyPreferencesOut)
def family_preferences(db: Session = Depends(get_db), user: User = Depends(only_family)):
    """Perfil registrado de la familia postulante: la base de la selección simulada con IA.

    Es de solo lectura (lo define el expediente; lo gestiona el equipo técnico), así que
    la familia no puede «ajustar filtros» para obtener otros resultados.
    """
    fam = _require_enabled(db, user)
    return FamilyPreferencesOut(
        code=fam.code, city=fam.city,
        pref_age_min=fam.pref_age_min, pref_age_max=fam.pref_age_max,
        accepts_siblings=fam.accepts_siblings, special_needs_openness=fam.special_needs_openness,
        pref_gender=fam.pref_gender, experience_years=fam.experience_years,
        home_stability=fam.home_stability,
    )


@router.get("/children", response_model=list[ChildProfileOut])
def list_profiles(db: Session = Depends(get_db), user: User = Depends(only_family)):
    """Selección asistida por IA (SIMULADA) dependiente de la familia postulante.

    No hay filtros manuales: la plataforma evalúa cada perfil con el motor de
    compatibilidad explicable (services/matching.py) usando el perfil de ESTA familia
    y devuelve los perfiles ya ordenados, con puntaje, razones y sugerencias.
    """
    fam = _require_enabled(db, user)
    sent = set(db.scalars(select(InterestExpression.child_id).where(InterestExpression.family_id == fam.id)))
    children = list(db.scalars(select(Child).order_by(Child.code)))

    # Ranking simulado con IA: puntaje explicable familia-menor, del más al menos compatible.
    ranked = sorted(
        ((c, evaluate_match(fam, c)) for c in children),
        key=lambda pair: (-pair[1].score, -pair[0].years_institutionalized, pair[0].code),
    )
    suggested_count = sum(
        1 for idx, (_c, m) in enumerate(ranked) if m.score >= SUGGESTED_MIN_SCORE or idx < SUGGESTED_TOP
    )
    log_event(
        db, user, "PERFILES_CONSULTADOS",
        f"familia={fam.code} perfiles={len(children)} sugeridos={suggested_count}",
    )

    out: list[ChildProfileOut] = []
    for idx, (c, match) in enumerate(ranked):
        # Razones explicables: los 3 factores que más aportan al puntaje.
        reasons = [
            f.detail
            for f in sorted(match.factors, key=lambda x: x.score * x.weight, reverse=True)[:3]
        ]
        out.append(
            ChildProfileOut(
                code=c.code, alias=c.alias, age=c.age, gender=c.gender,
                has_sibling_group=c.has_sibling_group, special_needs_level=c.special_needs_level,
                years_waiting=c.years_institutionalized, city=c.city, bio=c.bio,
                interests=[t.strip() for t in c.interests.split(",") if t.strip()],
                fits_preferences=_fits(fam, c), interest_sent=c.id in sent,
                match_score=match.score, match_reasons=reasons,
                suggested=match.score >= SUGGESTED_MIN_SCORE or idx < SUGGESTED_TOP,
            )
        )
    return out


@router.post("/children/{code}/interest", status_code=201)
def express_interest(
    code: str, body: InterestIn, db: Session = Depends(get_db), user: User = Depends(only_family)
):
    fam = _require_enabled(db, user)
    child = db.scalar(select(Child).where(Child.code == code))
    if child is None:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")
    already = db.scalar(
        select(InterestExpression.id).where(
            InterestExpression.family_id == fam.id, InterestExpression.child_id == child.id
        )
    )
    if already is not None:
        raise HTTPException(status_code=409, detail="Ya manifestaste interés en este perfil")
    db.add(InterestExpression(family_id=fam.id, child_id=child.id, note=body.note.strip()))
    db.commit()
    log_event(db, user, "INTERES_MANIFESTADO", f"familia={fam.code} perfil={child.code}")
    return {"ok": True, "message": "Recibimos tu interés. El equipo técnico lo evaluará y se pondrá en contacto contigo."}
