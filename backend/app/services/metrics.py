"""Indicadores de eficiencia (los usan el panel y los reportes)."""
from __future__ import annotations

from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Expediente, MatchDecision


def compute_metrics(db: Session) -> dict:
    exps = list(db.scalars(select(Expediente)))
    completed = [e for e in exps if e.audit_started_at and e.audit_completed_at]
    minutes = [(e.audit_completed_at - e.audit_started_at).total_seconds() / 60 for e in completed]
    avg_platform = round(sum(minutes) / len(minutes), 1) if minutes else None
    baseline = settings.manual_audit_baseline_minutes
    reduction = round(100 * (1 - avg_platform / baseline), 1) if avg_platform is not None else None
    decisions = list(db.scalars(select(MatchDecision)))
    return {
        "expedientes_total": len(exps),
        "por_estado": dict(Counter(e.status for e in exps)),
        "por_rejap": dict(Counter(e.rejap_status for e in exps)),
        "auditorias_completadas": len(completed),
        "tiempo_promedio_plataforma_min": avg_platform,
        "tiempo_base_manual_min": baseline,
        "reduccion_pct": reduction,
        "vinculaciones_validadas": sum(1 for d in decisions if d.decision == "validada"),
        "vinculaciones_descartadas": sum(1 for d in decisions if d.decision == "descartada"),
        "nota": (
            "La línea base manual es un supuesto configurable; debe reemplazarse con el "
            "diagnóstico real del SEDEGES. Los tiempos de los expedientes de ejemplo son simulados."
        ),
    }
