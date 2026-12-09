"""Interoperabilidad con el REJAP (Registro Judicial de Antecedentes Penales).

No existe una API pública del REJAP, por lo que el prototipo usa un cliente
SIMULADO detrás de un puerto. Cuando exista un convenio de interoperabilidad,
solo hay que implementar `RejapClient` con la integración real (idealmente con
autenticación mutua y registro de cada consulta) y cambiar `get_rejap_client`.

Regla del simulador (para poder demostrar los tres escenarios):
  - CI terminada en 9  -> con_antecedentes
  - CI terminada en 0  -> no_disponible (simula caída del servicio)
  - cualquier otra     -> sin_antecedentes
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol


@dataclass
class RejapResult:
    status: str  # sin_antecedentes | con_antecedentes | no_disponible
    reference: str | None
    checked_at: datetime


class RejapClient(Protocol):
    def check(self, ci_number: str) -> RejapResult: ...


class MockRejapClient:
    def check(self, ci_number: str) -> RejapResult:
        now = datetime.now(timezone.utc)
        last = ci_number.strip()[-1:]
        if last == "0":
            return RejapResult("no_disponible", None, now)
        digest = hashlib.sha256(f"{ci_number}{now.date()}".encode()).hexdigest()[:10].upper()
        reference = f"SIM-REJAP-{digest}"
        status = "con_antecedentes" if last == "9" else "sin_antecedentes"
        return RejapResult(status, reference, now)


def get_rejap_client() -> RejapClient:
    return MockRejapClient()
