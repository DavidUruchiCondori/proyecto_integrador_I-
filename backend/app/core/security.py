"""Seguridad Zero-Trust.

Principios aplicados:
- Nunca se confía en la red: cada petición lleva un JWT que se verifica.
- El usuario se vuelve a cargar de la base de datos en cada petición, así que
  desactivar una cuenta surte efecto de inmediato (no basta con un token válido).
- Mínimo privilegio: cada endpoint declara los roles que admite.
- Toda acción relevante queda en el registro de auditoría.
"""
import contextvars
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import AuditLog, Role, User
from app.db.session import get_db

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

# Datos de la petición en curso (IP e identificador). Los fija el middleware de main.py y los lee
# `log_event`, de modo que TODO evento queda con su IP y se puede correlacionar con la fila HTTP.
request_ctx: contextvars.ContextVar[dict] = contextvars.ContextVar("request_ctx", default={})


def client_ip(request: Request) -> str:
    """IP del cliente. Tras nginx llega en X-Forwarded-For (en producción, solo confiar en un proxy propio)."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    return (request.client.host if request.client else "?")[:45]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:  # p. ej. contraseña de más de 72 bytes: nunca pudo ser la correcta
        return False


def create_access_token(user: User) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_minutes)
    payload = {"sub": str(user.id), "role": user.role.value, "exp": expire}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def get_current_user(
    request: Request, token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciales inválidas o sesión expirada",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
        user_id = int(payload.get("sub"))
    except (JWTError, TypeError, ValueError):
        raise unauthorized

    user = db.get(User, user_id)
    # Re-verificación en cada petición: usuario existente, activo y con el mismo rol.
    if user is None or not user.active or user.role.value != payload.get("role"):
        raise unauthorized
    # El middleware de bitácora lee esto para atribuir la petición HTTP a la persona correcta.
    request.state.audit_user = (user.id, user.username, user.role.value)
    return user


def require_roles(*roles: Role):
    """Dependencia que exige que el usuario tenga alguno de los roles dados."""

    def checker(
        request: Request,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        if user.role not in roles:
            log_event(db, user, "ACCESO_DENEGADO", f"{request.method} {request.url.path}")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tu rol no tiene permiso para esta operación",
            )
        return user

    return checker


# Grupos de roles reutilizables.
STAFF_ROLES = (Role.tecnico, Role.supervisor)  # operan expedientes
INTERNAL_ROLES = (Role.tecnico, Role.supervisor, Role.auditor)  # personal institucional
# Bitácora completa y reportes sensibles (usuarios, logs): solo el rol más alto del sistema.
# Si algún día se crea un rol «administrador», se agrega aquí y queda aplicado en todo el backend.
LOG_ROLES = (Role.supervisor,)


def log_event(db: Session, user: User | None, action: str, detail: str = "") -> None:
    ctx = request_ctx.get()
    db.add(
        AuditLog(
            user_id=user.id if user else None,
            username=user.username if user else "anonimo",
            role=user.role.value if user else None,
            action=action[:60],
            detail=detail[:2000],
            category="evento",
            ip=ctx.get("ip"),
            request_id=ctx.get("request_id"),
        )
    )
    db.commit()
