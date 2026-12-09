from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Base de datos: PostgreSQL+pgvector en Docker, SQLite para desarrollo rápido.
    database_url: str = "sqlite:///./sedeges_demo.db"

    # Seguridad (Zero-Trust: todo token es corto y se valida en cada petición).
    secret_key: str = "cambiar-en-produccion-clave-demo"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30

    # Bloqueo por intentos de ingreso fallidos (por usuario y por IP). Ajusta estos valores
    # si el documento del proyecto define otros (p. ej. 3 intentos / 300 s).
    login_max_failures: int = 5
    login_lockout_seconds: int = 300
    login_ip_max_failures: int = 30  # intentos fallidos desde una misma IP (cualquier usuario)

    # Reportes: Bolivia no usa horario de verano (UTC-4 todo el año).
    report_utc_offset_hours: int = -4
    report_max_rows_xlsx: int = 50_000
    report_max_rows_pdf: int = 3_000

    # Carpeta donde se guardan los documentos subidos (datos sintéticos).
    upload_dir: str = "./uploads"

    # Línea base de auditoría manual en minutos por expediente.
    # SUPUESTO de demo: se reemplaza con el diagnóstico real del SEDEGES
    # (objetivo específico 1 del proyecto).
    manual_audit_baseline_minutes: int = 120

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # --- Recuperación de contraseña -----------------------------------------
    # El enlace del correo apunta a {frontend_url}/#reset=<token>.
    frontend_url: str = "http://localhost:5173"
    reset_token_minutes: int = 30
    # Correo saliente. Con Docker Compose se usa Mailpit (bandeja de pruebas en http://localhost:8025).
    # Sin SMTP_HOST el enlace solo se escribe en el log del backend (modo desarrollo).
    smtp_host: str = ""
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False  # True para Gmail/Outlook (puerto 587)
    smtp_from: str = "SEDEGES Adopciones <no-responder@sedeges.local>"

    # --- Verificación documental -------------------------------------------
    # Idioma(s) de Tesseract; si "spa" no está instalado se usa el que haya.
    ocr_languages: str = "spa+eng"

    # --- Google Document AI (opcional; apagado por defecto) -----------------
    # Para activarlo: DOCAI_ENABLED=true + proyecto/ubicación/procesador y un token
    # (DOCAI_ACCESS_TOKEN, p. ej. `gcloud auth print-access-token`) o credenciales
    # de aplicación por defecto (pip install google-auth). Si falla, se usa el OCR local.
    docai_enabled: bool = False
    docai_project_id: str = ""
    docai_location: str = "us"
    docai_processor_id: str = ""
    docai_access_token: str = ""
    docai_endpoint: str = ""  # solo pruebas: sustituye https://{location}-documentai.googleapis.com

    # --- Verificación de identidad (IDV/KYC) ---------------------------------
    # «local»: la plataforma guarda las capturas y un supervisor decide (o un webhook
    # simulado). Un proveedor externo futuro se integra aquí sin tocar los routers.
    idv_provider: str = "local"
    # Secreto para validar la firma HMAC-SHA256 del webhook (cabecera X-IDV-Signature).
    # Si queda vacío, /api/idv/webhook responde 503: nunca se aceptan eventos sin firma.
    idv_webhook_secret: str = ""
    # Tamaño máximo de cada captura (anverso, reverso o selfie) en MB.
    idv_max_image_mb: int = 8


settings = Settings()
