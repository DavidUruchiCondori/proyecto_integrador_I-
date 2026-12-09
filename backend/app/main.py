import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.db.models import Base  # noqa: F401  (registra modelos)
from app.db.session import Base as DeclBase
from app.db.migrate import ensure_schema
from app.db.session import SessionLocal, engine
from app.core.security import client_ip, request_ctx
from app.db.models import AuditLog
from app.routers import auth, expedientes, family, idv, matching, metrics, reports
from app.seed import backfill_demo_emails, seed

log = logging.getLogger("sedeges.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if engine.dialect.name == "postgresql":
        from sqlalchemy import text

        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    if settings.secret_key.startswith("cambiar") or len(settings.secret_key) < 32:
        log.warning("SECRET_KEY débil o por defecto: define una clave larga y aleatoria antes de usar datos reales.")
    ensure_schema(engine)  # agrega columnas nuevas a bases creadas con versiones anteriores
    DeclBase.metadata.create_all(engine)
    with SessionLocal() as db:
        seed(db)
        backfill_demo_emails(db)
    yield


app = FastAPI(
    title="Plataforma de Gestión de Adopciones (prototipo)",
    description="Prototipo con datos sintéticos. La IA sugiere; la decisión es siempre humana.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (auth.router, expedientes.router, family.router, idv.router, matching.router, metrics.router, reports.router):
    app.include_router(r)

# La consulta de la bitácora ya deja su propio evento; registrar además cada lectura sería ruido circular.
_NO_HTTP_LOG_PREFIXES = ("/api/audit-log",)


def _write_http_log(rid: str, ip: str, method: str, path: str, status_code: int, ms: int, who: tuple | None) -> None:
    with SessionLocal() as db:
        uid, username, role = who if who else (None, "anonimo", None)
        db.add(AuditLog(
            user_id=uid, username=username, role=role, action="PETICION_HTTP",
            detail=f"{method} {path} {status_code} ({ms} ms)", category="http",
            ip=ip, method=method, path=path[:200], status_code=status_code, duration_ms=ms, request_id=rid,
        ))
        db.commit()


@app.middleware("http")
async def access_log(request: Request, call_next):
    """Registra TODA petición a la API: quién, desde qué IP, qué ruta, qué respondió el servidor y cuánto tardó.

    Nunca se guarda el cuerpo, la cabecera Authorization ni la query string (podrían llevar datos sensibles).
    """
    path = request.url.path
    if not path.startswith("/api/") or path == "/api/health" or request.method == "OPTIONS" \
            or path.startswith(_NO_HTTP_LOG_PREFIXES):
        return await call_next(request)
    rid, ip = uuid.uuid4().hex[:12], client_ip(request)
    token = request_ctx.set({"ip": ip, "request_id": rid})
    started = time.perf_counter()
    status_code = 500  # si la app revienta antes de responder, queda registrado como error del servidor
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        try:
            await run_in_threadpool(
                _write_http_log, rid, ip, request.method, path, status_code,
                int((time.perf_counter() - started) * 1000), getattr(request.state, "audit_user", None),
            )
        except Exception:  # la bitácora nunca debe tumbar la petición del usuario
            log.exception("No se pudo escribir la bitácora HTTP")
        request_ctx.reset(token)


@app.get("/api/health")
def health():
    return {"status": "ok", "database": engine.dialect.name}
