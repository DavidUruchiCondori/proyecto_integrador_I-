"""Migración ligera para bases ya creadas con una versión anterior del prototipo.

`create_all` crea tablas que faltan pero NO agrega columnas nuevas a tablas
existentes. Aquí se agregan (idempotente) para no obligar a borrar la base.
En un sistema real esto lo haría Alembic con migraciones versionadas.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

# tabla -> [(columna, tipo SQL portable)]
COLUMN_ADDITIONS: dict[str, list[tuple[str, str]]] = {
    "documents": [("sha256", "VARCHAR(64)"), ("verification", "JSON")],
    "users": [
        ("email", "VARCHAR(254)"),
        # Verificación de identidad (IDV/KYC): estado de la cuenta y última sesión.
        ("idv_status", "VARCHAR(20) DEFAULT 'pending'"),
        ("idv_provider", "VARCHAR(30)"),
        ("idv_session_id", "VARCHAR(64)"),
        ("idv_decided_at", "TIMESTAMP"),
        ("idv_reason", "VARCHAR(300)"),
    ],
    "audit_log": [
        ("role", "VARCHAR(20)"), ("ip", "VARCHAR(45)"),
        ("category", "VARCHAR(12) DEFAULT 'evento'"),
        ("method", "VARCHAR(10)"), ("path", "VARCHAR(200)"),
        ("status_code", "INTEGER"), ("duration_ms", "INTEGER"), ("request_id", "VARCHAR(16)"),
    ],
}
# tabla -> índices (idempotentes) que se crean solo si la tabla ya existía
INDEX_STATEMENTS: dict[str, list[str]] = {
    "documents": [
        "CREATE INDEX IF NOT EXISTS ix_documents_sha256 ON documents (sha256)",
        "CREATE INDEX IF NOT EXISTS ix_documents_expediente_id ON documents (expediente_id)",
    ],
    "users": ["CREATE INDEX IF NOT EXISTS ix_users_email ON users (email)"],
    "audit_log": [
        "CREATE INDEX IF NOT EXISTS ix_audit_log_created_at ON audit_log (created_at)",
        "CREATE INDEX IF NOT EXISTS ix_audit_log_action ON audit_log (action)",
        "CREATE INDEX IF NOT EXISTS ix_audit_log_category ON audit_log (category)",
        "CREATE INDEX IF NOT EXISTS ix_audit_log_request_id ON audit_log (request_id)",
    ],
}


def migration_statements(existing: dict[str, set[str]]) -> list[str]:
    """SQL necesario dado el mapa tabla -> columnas existentes (tablas ausentes se ignoran)."""
    statements: list[str] = []
    for table, columns in COLUMN_ADDITIONS.items():
        if table not in existing:
            continue  # la tabla se creará completa con create_all
        for name, sql_type in columns:
            if name not in existing[table]:
                statements.append(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")
    for table, indexes in INDEX_STATEMENTS.items():
        if existing.get(table):
            statements.extend(indexes)
    return statements


def ensure_schema(engine: "Engine") -> list[str]:
    """Aplica la migración y devuelve las sentencias ejecutadas."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    existing = {t: {c["name"] for c in inspector.get_columns(t)} for t in inspector.get_table_names()}
    statements = migration_statements(existing)
    with engine.begin() as conn:
        for sql in statements:
            conn.execute(text(sql))
    return statements
