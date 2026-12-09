"""Configuración común: base y carpeta de subidas temporales ANTES de importar la app.

Por defecto las pruebas usan SQLite temporal (rápido). Para correrlas contra PostgreSQL real:

    TEST_DATABASE_URL=postgresql+psycopg://sedeges:sedeges_demo@localhost:5432/sedeges_test pytest -v
"""
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ.setdefault("DATABASE_URL", os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db")
os.environ.setdefault("UPLOAD_DIR", f"{_tmp}/uploads")

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _fresh_test_database():
    """Con TEST_DATABASE_URL (PostgreSQL) se parte siempre de tablas vacías: la base persiste entre corridas."""
    if os.environ.get("TEST_DATABASE_URL"):
        from sqlalchemy import text

        import app.db.models  # noqa: F401  (registra las tablas)
        from app.db.session import Base, engine

        if engine.dialect.name == "postgresql":
            with engine.begin() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.drop_all(engine)
    yield
