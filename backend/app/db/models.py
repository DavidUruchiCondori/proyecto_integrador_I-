import enum
from datetime import datetime, timezone

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, DateTime, Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.db.session import Base

# Dimensión del vector de perfil (ver app/services/matching.py).
EMBEDDING_DIM = 5


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Guarda siempre en UTC y devuelve datetimes con zona (SQLite devuelve naive)."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class VectorType(TypeDecorator):
    """Usa pgvector en PostgreSQL y JSON en SQLite (desarrollo/pruebas)."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import Vector

            return dialect.type_descriptor(Vector(EMBEDDING_DIM))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value, dialect):
        return None if value is None else [float(x) for x in value]

    def process_result_value(self, value, dialect):
        return None if value is None else [float(x) for x in value]


class Role(str, enum.Enum):
    tecnico = "tecnico"  # personal técnico: carga y audita expedientes
    supervisor = "supervisor"  # valida resultados y vinculaciones
    auditor = "auditor"  # solo lectura + registro de accesos
    familia = "familia"  # familia postulante: solo ve y completa SU expediente


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(120))
    role: Mapped[Role] = mapped_column(Enum(Role))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Solo para el rol familia: a qué familia pertenece la cuenta.
    family_id: Mapped[int | None] = mapped_column(ForeignKey("families.id"), nullable=True)
    # Correo al que se envía el enlace de recuperación de contraseña.
    email: Mapped[str | None] = mapped_column(String(254), nullable=True, index=True)
    # --- Verificación de identidad (IDV/KYC) --------------------------------
    # pending: sin verificación enviada · in_review: capturas en revisión
    # approved/rejected: decisión final (webhook del proveedor o panel de supervisión).
    idv_status: Mapped[str] = mapped_column(String(20), default="pending")
    idv_provider: Mapped[str | None] = mapped_column(String(30), nullable=True)
    idv_session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    idv_decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    idv_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)


class IdvSession(Base):
    """Sesión de verificación de identidad (IDV/KYC).

    Cada intento del usuario crea una fila con `session_id` único: es la llave con la
    que el proveedor (o el panel de supervisión) reporta la decisión. La evidencia
    (anverso, reverso, selfie) vive SOLO en disco bajo `settings.upload_dir/idv/`;
    aquí solo se guardan metadatos, nunca las imágenes.
    """

    __tablename__ = "idv_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','in_review','approved','rejected')", name="ck_idv_session_status"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    provider: Mapped[str] = mapped_column(String(30), default="local")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    # pending | in_review | approved | rejected
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(50), nullable=True)  # webhook:<proveedor> | <usuario>
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)
    # Metadatos de las capturas [{kind, filename, size, sha256}]: nunca las imágenes.
    artifacts: Mapped[list] = mapped_column(JSON, default=list)
    # Señales declaradas de la prueba de vida (informativas: la decisión es humana).
    liveness: Mapped[dict] = mapped_column(JSON, default=dict)


class PasswordReset(Base):
    """Solicitud de recuperación de contraseña.

    Nunca se guarda el token en claro: solo su huella SHA-256. El token es de un solo uso
    y vence a los pocos minutos (ver `reset_token_minutes`).
    """

    __tablename__ = "password_resets"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class AuditLog(Base):
    """Registro de accesos y acciones (trazabilidad exigida por Zero-Trust).

    Hay dos tipos de fila (`category`):
    - «evento»: acción de negocio con significado (LOGIN, EXPEDIENTE_VALIDADO, REPORTE_EXPORTADO…).
    - «http»:   una fila por cada petición a la API (método, ruta, código de respuesta, IP, duración).
    Ambas comparten `request_id`, así que se puede reconstruir qué petición produjo cada evento.
    Nunca se guardan contraseñas, tokens, cuerpos de petición ni números de cédula completos.
    """

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    username: Mapped[str] = mapped_column(String(50))
    action: Mapped[str] = mapped_column(String(60), index=True)
    detail: Mapped[str] = mapped_column(Text, default="")
    role: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    category: Mapped[str] = mapped_column(String(12), default="evento", index=True)  # evento | http
    method: Mapped[str | None] = mapped_column(String(10), nullable=True)
    path: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)


class Family(Base):
    """Familia postulante. Datos 100 % sintéticos en el prototipo."""

    __tablename__ = "families"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    city: Mapped[str] = mapped_column(String(60))
    # Perfil de preferencias/capacidades (insumo del matching).
    pref_age_min: Mapped[int] = mapped_column(Integer)
    pref_age_max: Mapped[int] = mapped_column(Integer)
    accepts_siblings: Mapped[bool] = mapped_column(Boolean, default=False)
    special_needs_openness: Mapped[int] = mapped_column(Integer, default=0)  # 0 ninguna, 1 leve, 2 amplia
    experience_years: Mapped[int] = mapped_column(Integer, default=0)  # con niñez/crianza
    has_children: Mapped[bool] = mapped_column(Boolean, default=False)
    household_size: Mapped[int] = mapped_column(Integer, default=2)
    home_stability: Mapped[int] = mapped_column(Integer, default=2)  # 0 baja .. 2 alta (informe socioeconómico)
    pref_gender: Mapped[str] = mapped_column(String(10), default="any")  # any | f | m
    embedding: Mapped[list | None] = mapped_column(VectorType, nullable=True)

    expedientes: Mapped[list["Expediente"]] = relationship(back_populates="family")


class Child(Base):
    """Niña, niño o adolescente declarado en situación de adoptabilidad. Datos sintéticos."""

    __tablename__ = "children"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    alias: Mapped[str] = mapped_column(String(40))  # iniciales, nunca nombre completo
    age: Mapped[int] = mapped_column(Integer)
    gender: Mapped[str] = mapped_column(String(10))  # f | m
    has_sibling_group: Mapped[bool] = mapped_column(Boolean, default=False)
    special_needs_level: Mapped[int] = mapped_column(Integer, default=0)  # 0 ninguna, 1 leve, 2 alta
    needs_experienced_family: Mapped[int] = mapped_column(Integer, default=0)  # 0 no, 1 sí, 2 imprescindible
    needs_stability: Mapped[int] = mapped_column(Integer, default=1)  # 0 baja .. 2 alta
    years_institutionalized: Mapped[int] = mapped_column(Integer, default=0)
    # Perfil descriptivo no identificatorio (se muestra a familias con expediente validado).
    city: Mapped[str] = mapped_column(String(60), default="")
    bio: Mapped[str] = mapped_column(Text, default="")
    interests: Mapped[str] = mapped_column(String(200), default="")  # separados por coma
    embedding: Mapped[list | None] = mapped_column(VectorType, nullable=True)


class Expediente(Base):
    __tablename__ = "expedientes"
    __table_args__ = (
        UniqueConstraint("family_id", name="uq_expediente_family"),  # un expediente por familia
        CheckConstraint(
            "status IN ('en_auditoria','auditado','validado','observado')", name="ck_expediente_status"
        ),
        CheckConstraint(
            "rejap_status IN ('pendiente','sin_antecedentes','con_antecedentes','no_disponible')",
            name="ck_expediente_rejap",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"))
    status: Mapped[str] = mapped_column(String(30), default="en_auditoria")
    # en_auditoria | auditado | validado | observado
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    audit_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    audit_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    rejap_status: Mapped[str] = mapped_column(String(20), default="pendiente")
    # pendiente | sin_antecedentes | con_antecedentes | no_disponible
    rejap_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    rejap_reference: Mapped[str | None] = mapped_column(String(60), nullable=True)
    validated_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    # Minutos de revisión manual estimados para este expediente (línea base).
    manual_baseline_minutes: Mapped[int] = mapped_column(Integer, default=120)

    family: Mapped[Family] = relationship(back_populates="expedientes")
    documents: Mapped[list["Document"]] = relationship(
        back_populates="expediente", cascade="all, delete-orphan"
    )


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_document_confidence"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    expediente_id: Mapped[int] = mapped_column(ForeignKey("expedientes.id"), index=True)
    doc_type: Mapped[str] = mapped_column(String(40))  # ver app/services/requirements.py
    filename: Mapped[str] = mapped_column(String(200))
    stored_path: Mapped[str] = mapped_column(String(300))
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    extracted_fields: Mapped[dict] = mapped_column(JSON, default=dict)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    ocr_engine: Mapped[str] = mapped_column(String(30), default="")
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    uploaded_by: Mapped[str] = mapped_column(String(50), default="")
    # Huella SHA-256 del archivo: detecta el mismo archivo repetido en uno o varios expedientes.
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # Instantánea de la verificación al subir: tipo detectado, puntajes, confianza por campo
    # y comprobaciones registradas (p. ej. archivo repetido). Ver app/services/verification.py.
    verification: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    expediente: Mapped[Expediente] = relationship(back_populates="documents")


class MatchDecision(Base):
    """Decisión humana sobre una sugerencia de matching (la IA solo sugiere)."""

    __tablename__ = "match_decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"))
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id"))
    score: Mapped[float] = mapped_column(Float)
    decision: Mapped[str] = mapped_column(String(20))  # validada | descartada
    note: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[str] = mapped_column(String(50))
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class InterestExpression(Base):
    """Una familia habilitada manifiesta interés en un perfil. NO vincula: el equipo técnico decide."""

    __tablename__ = "interest_expressions"

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"))
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id"))
    note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="pendiente")  # pendiente | en_revision
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
