from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    full_name: str
    role: str
    family_id: int | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class FamilyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    display_name: str
    city: str
    pref_age_min: int
    pref_age_max: int
    accepts_siblings: bool
    special_needs_openness: int
    experience_years: int
    has_children: bool
    household_size: int
    home_stability: int
    pref_gender: str


class ChildOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    alias: str
    age: int
    gender: str
    has_sibling_group: bool
    special_needs_level: int
    needs_experienced_family: int
    needs_stability: int
    years_institutionalized: int
    city: str = ""
    bio: str = ""
    interests: str = ""


class CheckOut(BaseModel):
    code: str
    level: str  # error | warn | info
    message: str


class RequirementOut(BaseModel):
    key: str
    label: str
    status: str
    issues: list[str]
    document_id: int | None = None
    confidence: float | None = None
    fields: dict = {}
    checks: list[CheckOut] = []
    detected_type: str | None = None


class RequirementsSummary(BaseModel):
    total: int
    cumple: int
    revisar: int
    falta: int
    progress: float
    complete: bool


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    doc_type: str
    filename: str
    confidence: float
    ocr_engine: str
    extracted_fields: dict
    extracted_text: str
    uploaded_at: datetime
    uploaded_by: str
    verification: dict | None = None


class ExpedienteSummary(BaseModel):
    id: int
    family: FamilyOut
    status: str
    rejap_status: str
    created_at: datetime
    requirements: RequirementsSummary


class ExpedienteDetail(ExpedienteSummary):
    requirement_results: list[RequirementOut]
    documents: list[DocumentOut]
    rejap_reference: str | None
    rejap_checked_at: datetime | None
    audit_started_at: datetime | None
    audit_completed_at: datetime | None
    validated_by: str | None
    validated_at: datetime | None


class ExpedienteCreate(BaseModel):
    family_id: int


class FactorOut(BaseModel):
    key: str
    label: str
    score: float
    weight: float
    detail: str


class MatchOut(BaseModel):
    family_id: int
    family_code: str
    family_name: str
    city: str
    score: float
    profile_similarity: float
    factors: list[FactorOut]
    alerts: list[str]
    requires_review: bool


class DecisionIn(BaseModel):
    family_id: int
    child_id: int
    decision: str = Field(pattern="^(validada|descartada)$")
    note: str = Field(default="", max_length=1000)


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    family_id: int
    child_id: int
    score: float
    decision: str
    note: str
    decided_by: str
    decided_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    username: str
    action: str
    detail: str
    role: str | None = None
    ip: str | None = None
    category: str = "evento"
    method: str | None = None
    path: str | None = None
    status_code: int | None = None
    duration_ms: int | None = None
    request_id: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def level(self) -> str:
        from app.services.auditlog import severity

        return severity(self.action, self.status_code)

    # Texto legible (el detalle técnico sigue disponible en `detail`, `method` y `path`).
    @computed_field  # type: ignore[prop-decorator]
    @property
    def actor(self) -> str:
        from app.services.logtext import actor

        return actor(self.username)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def titulo(self) -> str:
        from app.services.logtext import title

        return title(self)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def descripcion(self) -> str:
        from app.services.logtext import describe

        return describe(self)


class ChildProfileOut(BaseModel):
    """Vista limitada y no identificatoria que ve una familia con expediente validado.

    La familia NO filtra perfiles como si fueran productos de un catálogo: el backend
    entrega los perfiles ya ordenados por la selección asistida por IA (simulada),
    calculada con el perfil registrado de ESA familia.
    """

    code: str
    alias: str
    age: int
    gender: str
    has_sibling_group: bool
    special_needs_level: int
    years_waiting: int
    city: str
    bio: str
    interests: list[str]
    fits_preferences: bool
    interest_sent: bool
    # Resultado de la selección asistida por IA (simulada) y su explicación.
    match_score: float = 0.0
    match_reasons: list[str] = Field(default_factory=list)
    suggested: bool = False


class FamilyAccessOut(BaseModel):
    enabled: bool
    reason: str


class FamilyPreferencesOut(BaseModel):
    """Perfil registrado de la familia postulante: insumo de la selección asistida por IA.

    Es de solo lectura para la familia: refleja lo declarado en su expediente.
    """

    code: str
    city: str
    pref_age_min: int
    pref_age_max: int
    accepts_siblings: bool
    special_needs_openness: int
    pref_gender: str
    experience_years: int
    home_stability: int


class InterestIn(BaseModel):
    note: str = Field(default="", max_length=500)


class InterestOut(BaseModel):
    id: int
    family_code: str
    family_name: str
    child_code: str
    child_alias: str
    note: str
    status: str
    created_at: datetime


class OcrSummary(BaseModel):
    engine: str
    confidence: float
    pages: int
    characters: int
    text_preview: str


class VerifyOut(BaseModel):
    """Resultado de verificar un archivo SIN guardarlo (pre-verificación / laboratorio de pruebas)."""

    filename: str
    sha256: str
    size: int
    declared_type: str
    declared_label: str
    detected_type: str | None
    detected_label: str | None
    type_scores: dict[str, float]
    ocr: OcrSummary
    fields: dict[str, str]
    field_confidence: dict[str, float]
    checks: list[CheckOut]
    status: str  # cumple | revisar
    note: str


class ForgotPasswordIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=254)  # usuario o correo


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=1, max_length=256)


class RegisterIn(BaseModel):
    """Registro público de una familia postulante (siempre rol «familia»)."""

    full_name: str = Field(min_length=3, max_length=120)  # nombre de la familia, p. ej. «Familia Pérez Gómez»
    username: str = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    email: str = Field(min_length=6, max_length=254)
    city: str = Field(min_length=2, max_length=60)
    password: str = Field(min_length=1, max_length=256)


class MessageOut(BaseModel):
    message: str


# --- Verificación de identidad (IDV/KYC) --------------------------------

class IdvStatusOut(BaseModel):
    """Estado de verificación de identidad del usuario autenticado."""

    idv_status: str  # pending | in_review | approved | rejected
    provider: str | None = None
    session_id: str | None = None
    decided_at: datetime | None = None
    reason: str | None = None


class IdvSessionStartedOut(BaseModel):
    session_id: str
    status: str  # in_review
    idv_status: str


class IdvArtifactOut(BaseModel):
    kind: str  # anverso | reverso | selfie
    filename: str
    size: int
    sha256: str


class IdvSessionOut(BaseModel):
    """Metadatos de una sesión (para el panel de supervisión): nunca incluye imágenes."""

    id: int
    session_id: str
    user_id: int
    username: str
    provider: str
    status: str
    reason: str | None
    decided_by: str | None
    decided_at: datetime | None
    created_at: datetime
    artifacts: list[IdvArtifactOut] = []
    liveness: dict = {}


class IdvDecisionIn(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    reason: str = Field(default="", max_length=300)
