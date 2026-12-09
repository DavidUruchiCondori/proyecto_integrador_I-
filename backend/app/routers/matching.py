from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import INTERNAL_ROLES, log_event, require_roles
from app.db.models import Child, Family, InterestExpression, MatchDecision, Role, User
from app.db.session import get_db
from app.schemas import ChildOut, DecisionIn, DecisionOut, InterestOut, MatchOut
from app.services.matching import eligible_families_query, evaluate_match, rank_for_child

router = APIRouter(prefix="/api", tags=["matching"])


@router.get("/children", response_model=list[ChildOut])
def list_children(db: Session = Depends(get_db), _: User = Depends(require_roles(*INTERNAL_ROLES))):
    return list(db.scalars(select(Child).order_by(Child.code)))


@router.get("/children/{child_id}/matches", response_model=list[MatchOut])
def child_matches(
    child_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles(*INTERNAL_ROLES))
):
    child = db.get(Child, child_id)
    if child is None:
        raise HTTPException(status_code=404, detail="Niña, niño o adolescente no encontrado")
    results = rank_for_child(db, child)
    log_event(db, user, "MATCHING_CONSULTADO", f"menor={child.code} candidatas={len(results)}")
    return [MatchOut(**{**asdict(r), "factors": [asdict(f) for f in r.factors]}) for r in results]


@router.post("/matches/decision", response_model=DecisionOut, status_code=201)
def record_decision(
    body: DecisionIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.tecnico, Role.supervisor)),
):
    """La IA solo sugiere: la vinculación exige una decisión humana registrada."""
    child = db.get(Child, body.child_id)
    family = db.get(Family, body.family_id)
    if child is None or family is None:
        raise HTTPException(status_code=404, detail="Familia o menor no encontrado")
    eligible_ids = {f.id for f in db.scalars(eligible_families_query())}
    if family.id not in eligible_ids:
        raise HTTPException(status_code=409, detail="La familia no tiene expediente auditado con REJAP sin antecedentes")
    if body.decision == "validada":
        # Un menor solo puede tener UNA vinculación validada vigente (la última decisión por familia manda).
        latest: dict[int, str] = {}
        for d in db.scalars(select(MatchDecision).where(MatchDecision.child_id == child.id).order_by(MatchDecision.id)):
            latest[d.family_id] = d.decision
        if "validada" in latest.values():
            log_event(db, user, "MATCH_RECHAZADO", f"menor={child.code} ya tiene vinculación validada")
            raise HTTPException(
                status_code=409,
                detail="Este menor ya tiene una vinculación validada. Descártala primero si hubo un error.",
            )
    decision = MatchDecision(
        family_id=family.id,
        child_id=child.id,
        score=evaluate_match(family, child).score,
        decision=body.decision,
        note=body.note,
        decided_by=user.username,
    )
    db.add(decision)
    db.commit()
    db.refresh(decision)
    log_event(db, user, f"MATCH_{body.decision.upper()}", f"menor={child.code} familia={family.code}")
    return decision


@router.get("/matches/decisions", response_model=list[DecisionOut])
def list_decisions(db: Session = Depends(get_db), _: User = Depends(require_roles(*INTERNAL_ROLES))):
    return list(db.scalars(select(MatchDecision).order_by(MatchDecision.decided_at.desc())))


@router.get("/interests", response_model=list[InterestOut])
def list_interests(db: Session = Depends(get_db), _: User = Depends(require_roles(*INTERNAL_ROLES))):
    """Familias que manifestaron interés en algún perfil (insumo para el equipo técnico)."""
    rows = db.scalars(select(InterestExpression).order_by(InterestExpression.created_at.desc()))
    out = []
    for r in rows:
        fam, child = db.get(Family, r.family_id), db.get(Child, r.child_id)
        out.append(InterestOut(id=r.id, family_code=fam.code, family_name=fam.display_name,
                               child_code=child.code, child_alias=child.alias, note=r.note,
                               status=r.status, created_at=r.created_at))
    return out
