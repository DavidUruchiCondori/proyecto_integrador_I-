"""Reglas de estado del expediente a partir del checklist y la consulta REJAP."""
from __future__ import annotations

from datetime import datetime, timezone

from app.db.models import Expediente
from app.services.requirements import RequirementResult, summarize


def recompute_status(exp: Expediente, results: list[RequirementResult]) -> None:
    if exp.status == "validado":
        return
    summary = summarize(results)
    if exp.rejap_status == "con_antecedentes":
        exp.status = "observado"
        exp.audit_completed_at = None
    elif summary["complete"] and exp.rejap_status == "sin_antecedentes":
        exp.status = "auditado"
        if exp.audit_completed_at is None:
            exp.audit_completed_at = datetime.now(timezone.utc)
    else:
        exp.status = "en_auditoria"
        exp.audit_completed_at = None
