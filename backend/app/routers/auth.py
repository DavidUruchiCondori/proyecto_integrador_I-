import logging
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    client_ip,
    create_access_token,
    get_current_user,
    hash_password,
    log_event,
    verify_password,
)
from app.db.models import Family, PasswordReset, Role, User
from app.db.session import get_db
from app.schemas import ForgotPasswordIn, MessageOut, RegisterIn, ResetPasswordIn, TokenOut, UserOut
from app.services import mailer, password_reset as pr
from app.services import validators as val

log = logging.getLogger("sedeges.auth")

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Límite contra fuerza bruta (en memoria; en producción usar Redis/WAF).
# Se cuenta por usuario (normalizado: «Tecnico» y «tecnico» son el mismo) y también por IP,
# para que no se pueda probar muchas cuentas distintas desde una misma conexión.
# Los valores salen de settings (login_max_failures, login_lockout_seconds, login_ip_max_failures).
_failures: dict[str, deque] = defaultdict(deque)
_ip_failures: dict[str, deque] = defaultdict(deque)
_DUMMY_HASH: str | None = None


def _purge(attempts: deque, now: float) -> None:
    while attempts and now - attempts[0] > settings.login_lockout_seconds:
        attempts.popleft()


def _check_lockout(username: str, ip: str) -> None:
    now = time.time()
    for attempts, limit in ((_failures[username], settings.login_max_failures),
                            (_ip_failures[ip], settings.login_ip_max_failures)):
        _purge(attempts, now)
        if len(attempts) >= limit:
            wait = max(1, int(settings.login_lockout_seconds - (now - attempts[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Demasiados intentos fallidos. Espera {-(-wait // 60)} minuto(s) e inténtalo de nuevo.",
                headers={"Retry-After": str(wait)},
            )


def _dummy_verify(password: str) -> None:
    """Gasta el mismo tiempo que una verificación real: así la respuesta no delata si el usuario existe."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("contraseña-de-relleno-0")
    verify_password(password, _DUMMY_HASH)


@router.post("/login", response_model=TokenOut)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    ip = client_ip(request)
    username = form.username.strip().lower()[:254]
    try:
        _check_lockout(username, ip)
    except HTTPException:
        log_event(db, None, "LOGIN_BLOQUEADO", f"usuario={username[:50]}")
        raise
    user = db.scalar(select(User).where(func.lower(User.username) == username)) if username else None
    password_ok = (
        verify_password(form.password, user.password_hash) if user is not None and len(form.password) <= 256
        else (_dummy_verify(form.password[:256]) or False)
    )
    if not user or not user.active or not password_ok:
        _failures[username].append(time.time())
        _ip_failures[ip].append(time.time())
        log_event(db, None, "LOGIN_FALLIDO", f"usuario={username[:50]}")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario o contraseña incorrectos")
    _failures.pop(username, None)
    request.state.audit_user = (user.id, user.username, user.role.value)  # la fila HTTP ya no sale como «anónimo»
    log_event(db, user, "LOGIN", "")
    return TokenOut(
        access_token=create_access_token(user),
        user=UserOut(id=user.id, username=user.username, full_name=user.full_name, role=user.role.value, family_id=user.family_id),
    )


@router.post("/logout", response_model=MessageOut)
def logout(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """El token es sin estado (JWT corto): el cierre real lo hace el navegador al descartarlo; aquí queda constancia."""
    log_event(db, user, "LOGOUT", "")
    return MessageOut(message="Sesión cerrada.")


# ------------------------------------------------------------- registro ----

# El formato del correo se valida en services/validators.py (el correo REAL se comprueba al recibir el mensaje).
REGISTER_MAX_REQUESTS = 5
REGISTER_WINDOW_SECONDS = 900
_register_attempts: dict[str, deque] = defaultdict(deque)


def _register_limited(key: str) -> bool:
    now = time.time()
    attempts = _register_attempts[key]
    while attempts and now - attempts[0] > REGISTER_WINDOW_SECONDS:
        attempts.popleft()
    if len(attempts) >= REGISTER_MAX_REQUESTS:
        return True
    attempts.append(now)
    return False


def _next_family_code(db: Session) -> str:
    """FAM-010, FAM-011, ... (el siguiente libre después del mayor existente)."""
    highest = 0
    for code in db.scalars(select(Family.code)):
        m = re.fullmatch(r"FAM-(\d+)", code)
        if m:
            highest = max(highest, int(m.group(1)))
    return f"FAM-{highest + 1:03d}"


def _email_taken(db: Session, email: str) -> bool:
    """¿Ya existe una cuenta con este correo? Compara la forma canónica (Gmail ignora puntos y «+etiqueta»)."""
    canon = val.canonical_email(email)
    domains = val.email_domain_variants(email)
    rows = db.scalars(select(User.email).where(or_(*[func.lower(User.email).like(f"%@{d}") for d in domains])))
    return any(e and val.canonical_email(e) == canon for e in rows)


def _reject_register(db: Session, code: int, detail: str, why: str):
    log_event(db, None, "REGISTRO_RECHAZADO", why)
    raise HTTPException(status_code=code, detail=detail)


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Crea una cuenta de FAMILIA con correo real. Nunca crea personal institucional (ese rol lo asigna el equipo).

    Deja la sesión iniciada y envía un correo de bienvenida; ese mismo correo es el que recibirá
    el enlace de recuperación de contraseña. El correo se pide UNA sola vez.
    """
    if _register_limited(f"ip:{client_ip(request)}"):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiados registros desde esta conexión. Espera unos minutos e inténtalo de nuevo.",
        )

    username = body.username.strip().lower()
    email = body.email.strip().lower()
    full_name = val.clean_text(body.full_name)
    city = val.clean_text(body.city)

    for problem in (
        val.family_name_problem(full_name), val.city_problem(city),
        val.username_problem(username), val.email_problem(email),
    ):
        if problem:
            _reject_register(db, 422, problem, "datos no válidos")
    if db.scalar(select(User.id).where(func.lower(User.username) == username)) is not None:
        _reject_register(db, 409, "Ese nombre de usuario ya está en uso. Elige otro.", "usuario repetido")
    if _email_taken(db, email):
        _reject_register(
            db, 409, "Ese correo ya tiene una cuenta. Usa «¿Olvidaste tu contraseña?» para recuperarla.", "correo repetido"
        )
    problems = pr.password_problems(body.password, username, email)
    if problems:
        _reject_register(db, 422, "Contraseña no válida: " + "; ".join(problems) + ".", "contraseña no válida")

    # Familia nueva con preferencias neutras: se afinan después con el equipo técnico.
    # Si dos registros simultáneos chocan (mismo usuario/correo o mismo código FAM), la base lo rechaza
    # y aquí se responde con un mensaje claro en lugar de un error 500.
    password_hash = hash_password(body.password)
    user = family = None
    for _attempt in range(3):
        family = Family(
            code=_next_family_code(db), display_name=full_name, city=city, pref_age_min=0, pref_age_max=17,
        )
        db.add(family)
        db.flush()
        user = User(
            username=username, full_name=full_name, email=email, role=Role.familia,
            family_id=family.id, password_hash=password_hash,
        )
        db.add(user)
        try:
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            if db.scalar(select(User.id).where(func.lower(User.username) == username)) is not None:
                _reject_register(db, 409, "Ese nombre de usuario ya está en uso. Elige otro.", "usuario repetido (carrera)")
            if _email_taken(db, email):
                _reject_register(db, 409, "Ese correo ya tiene una cuenta.", "correo repetido (carrera)")
            user = None  # choque de código FAM-xxx: se reintenta con el siguiente
    if user is None:
        _reject_register(db, 503, "No pudimos crear la cuenta en este momento. Inténtalo de nuevo.", "reintentos agotados")
    db.refresh(user)
    request.state.audit_user = (user.id, user.username, user.role.value)
    log_event(db, user, "REGISTRO", f"familia={family.code} correo={pr.mask_email(email)}")

    subject, text, html = mailer.welcome_email(full_name, username, settings.frontend_url)
    background.add_task(mailer.send_mail, settings, email, subject, text, html)
    return TokenOut(
        access_token=create_access_token(user),
        user=UserOut(id=user.id, username=user.username, full_name=user.full_name, role=user.role.value, family_id=user.family_id),
    )


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut(id=user.id, username=user.username, full_name=user.full_name, role=user.role.value, family_id=user.family_id)


# ----------------------------------------------- recuperación de contraseña ----

# Límite de solicitudes (en memoria; en producción usar Redis/WAF): por IP y por identificador.
RESET_MAX_REQUESTS = 5
RESET_WINDOW_SECONDS = 900
_reset_attempts: dict[str, deque] = defaultdict(deque)


def _rate_limited(key: str) -> bool:
    now = time.time()
    attempts = _reset_attempts[key]
    while attempts and now - attempts[0] > RESET_WINDOW_SECONDS:
        attempts.popleft()
    if len(attempts) >= RESET_MAX_REQUESTS:
        return True
    attempts.append(now)
    return False


_client_ip = client_ip  # alias histórico


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@router.post("/forgot-password", response_model=MessageOut)
def forgot_password(
    body: ForgotPasswordIn,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Envía un enlace de recuperación. La respuesta es la misma exista o no la cuenta."""
    identifier = body.identifier.strip()
    if _rate_limited(f"ip:{_client_ip(request)}") or _rate_limited(f"id:{identifier.lower()}"):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiadas solicitudes. Espera unos minutos e inténtalo de nuevo.",
        )

    user = db.scalar(
        select(User).where(or_(func.lower(User.username) == identifier.lower(), func.lower(User.email) == identifier.lower()))
    )
    if user is None or not user.active or not user.email:
        # Mismo mensaje y misma forma de respuesta: no se revela qué cuentas existen.
        log_event(db, None, "RECUPERACION_SIN_CUENTA", f"dato={pr.mask_email(identifier) if '@' in identifier else identifier[:3] + '***'}")
        return MessageOut(message=pr.GENERIC_MESSAGE)

    # Un solo enlace vigente por usuario: los anteriores quedan invalidados.
    now = datetime.now(timezone.utc)
    for old in db.scalars(select(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))):
        old.used_at = now
    token = pr.generate_token()
    db.add(PasswordReset(
        user_id=user.id, token_hash=pr.hash_token(token), expires_at=pr.expiry(settings.reset_token_minutes, now),
    ))
    db.commit()
    log_event(db, user, "RECUPERACION_SOLICITADA", f"correo={pr.mask_email(user.email)}")

    subject, text, html = mailer.reset_email(
        user.full_name, pr.reset_link(settings.frontend_url, token), settings.reset_token_minutes
    )
    background.add_task(mailer.send_mail, settings, user.email, subject, text, html)
    return MessageOut(message=pr.GENERIC_MESSAGE)


@router.post("/reset-password", response_model=MessageOut)
def reset_password(body: ResetPasswordIn, request: Request, db: Session = Depends(get_db)):
    """Cambia la contraseña con el token recibido por correo (un solo uso)."""
    invalid = HTTPException(status_code=400, detail="El enlace no es válido o ya venció. Solicita uno nuevo.")
    record = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == pr.hash_token(body.token)))
    now = datetime.now(timezone.utc)
    if record is None or record.used_at is not None or _utc(record.expires_at) < now:
        log_event(db, None, "RECUPERACION_FALLIDA", "token inválido, usado o vencido")
        raise invalid
    user = db.get(User, record.user_id)
    if user is None or not user.active:
        raise invalid

    problems = pr.password_problems(body.new_password, user.username, user.email)
    if problems:
        # El token NO se consume: la persona puede corregir la contraseña y reintentar.
        raise HTTPException(status_code=422, detail="Contraseña no válida: " + "; ".join(problems) + ".")

    user.password_hash = hash_password(body.new_password)
    record.used_at = now
    for other in db.scalars(select(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))):
        other.used_at = now
    db.commit()
    request.state.audit_user = (user.id, user.username, user.role.value)  # el token de un solo uso identifica a la persona
    _failures.pop(user.username, None)  # levanta un posible bloqueo por intentos fallidos
    log_event(db, user, "RECUPERACION_COMPLETADA", "contraseña actualizada")
    return MessageOut(message="Tu contraseña fue actualizada. Ya puedes ingresar con la nueva.")
