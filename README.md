# Plataforma de Gestión de Adopciones — Prototipo

Prototipo funcional para demostrar la idea: **auditoría documental asistida por IA**, **verificación REJAP (simulada)** y **sugerencias de compatibilidad explicables**, con seguridad **Zero-Trust** y **decisión siempre humana**.

> Todo el contenido es **sintético**. No uses datos reales de niñas, niños ni familias.

## Stack

| Capa | Tecnología |
|---|---|
| Frontend | React 18 + TypeScript + Vite + Tailwind |
| Backend | Python + FastAPI + SQLAlchemy |
| Base de datos | PostgreSQL + pgvector (SQLite para desarrollo rápido) |
| OCR / Document AI | Capa de texto de PDF, **Tesseract** (imágenes y PDF escaneados), **Google Document AI opcional** |
| Seguridad | JWT + 4 roles (familia, técnico, supervisor, auditor) + re-verificación por petición + aislamiento por familia + registro de auditoría |

## Cómo ejecutarlo

### Opción A — Docker (un solo comando)

```bash
docker compose up --build
```

Abre http://localhost:5173 · API y documentación: http://localhost:8000/docs

### Opción B — Sin Docker (SQLite)

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload                          # http://localhost:8000

# Frontend (otra terminal)
cd frontend
npm install
npm run dev                                            # http://localhost:5173
```

### Base de datos PostgreSQL

Con `docker compose up` la API usa **PostgreSQL 16 + pgvector** (`localhost:5432`, usuario `sedeges`, clave `sedeges_demo`, base `sedeges`; conéctate con DBeaver/pgAdmin/psql para ver las tablas `documents`, `expedientes`, etc.). Sin Docker se usa SQLite. Para apuntar a tu propio Postgres: `DATABASE_URL=postgresql+psycopg://usuario:clave@host:5432/base` (la extensión `vector` se crea sola).

- Las tablas se crean al arrancar. Si ya tenías una base de una versión anterior, **se agregan solas** las columnas nuevas (`documents.sha256`, `documents.verification`); no hace falta borrarla.
- Restricciones a nivel de base: un expediente por familia, estados válidos y confianza entre 0 y 1.
- `GET /api/health` indica con qué base está corriendo (`postgresql` o `sqlite`).

### Pruebas

```bash
cd backend
pip install -r requirements-dev.txt
pytest -v                                    # todo, con SQLite temporal
pytest tests/test_verification.py -v         # solo verificación de documentos (sin base de datos)

# Contra PostgreSQL real (crea una base vacía antes; las pruebas la reinician):
TEST_DATABASE_URL=postgresql+psycopg://sedeges:sedeges_demo@localhost:5432/sedeges_test pytest -v
```

`tests/test_verification.py` genera ~25 documentos sintéticos (PDF digitales, escaneos PNG, PDF solo-imagen, vencidos, mal clasificados, con CI distinta, borrosos, ejecutables disfrazados, PDF con JavaScript…) y comprueba que el resultado de cada uno es el esperado. Para tenerlos como archivos y subirlos a mano: `python -m tools.make_samples` (carpeta `backend/samples/`, con `manifest.json` que indica qué debe pasar con cada uno; las fechas son relativas a hoy, así que conviene regenerarlos).

## Registro de familias con correo real

Pantalla de ingreso → **Familias** → **Regístrate con tu correo**. Pide nombre de la familia, ciudad, usuario, correo (dos veces) y contraseña.

- Crea siempre una cuenta de rol **familia** con su propia ficha de familia (`FAM-0NN`) y deja la sesión iniciada. El personal institucional (técnico, supervisor, auditor) **no** se puede crear desde aquí.
- Envía un correo de bienvenida a esa dirección; ese mismo correo recibe el enlace de «¿Olvidaste tu contraseña?».
- El usuario y el correo son únicos (sin importar mayúsculas). La contraseña cumple las mismas reglas que al recuperarla. Hay límite de 5 registros por IP cada 15 minutos y cada alta queda en el registro de accesos (`REGISTRO`).
- Para que lleguen a otras personas (p. ej. el docente) el sistema debe tener el correo real configurado (`.\configurar-correo.ps1`) y `FRONTEND_URL` debe ser una dirección que esa persona pueda abrir: ver `cambiar-url.ps1`.

## Recuperación de contraseña

Flujo: **¿Olvidaste tu contraseña?** (pantalla de ingreso) → escribes usuario o correo → llega un enlace → creas la nueva contraseña.

- Con Docker, los correos de prueba **no salen a internet**: llegan a **Mailpit**, una bandeja local en <http://localhost:8025>. Abre ahí el correo y haz clic en el enlace.
- Las cuentas de demostración tienen correo `usuario@demo.sedeges.local` (p. ej. `tecnico@demo.sedeges.local`).
- Seguridad: el enlace es de un solo uso y vence a los 30 min; en la base solo se guarda su huella SHA-256 (nunca el token); al pedir uno nuevo el anterior se invalida; la respuesta es idéntica exista o no la cuenta (no revela usuarios); hay límite de solicitudes (5 por 15 min) y todo queda en el registro de accesos. La nueva contraseña exige 8+ caracteres con letras y números. Al cambiarla se levanta el bloqueo por intentos fallidos.
- Limitación conocida: las sesiones ya abiertas siguen válidas hasta que vence su token (30 min).
- Asignar un correo real a una cuenta (PostgreSQL): `docker compose exec db psql -U sedeges -d sedeges -c "UPDATE users SET email='tu@correo.com' WHERE username='tecnico';"`
- **Forma rápida (Windows):** `.\configurar-correo.ps1` pide tu correo de Gmail y la contraseña de aplicación, crea el `.env`, reinicia el sistema, asigna el correo al usuario que elijas y envía un correo de prueba.
- Para enviar correos reales a mano (Gmail con «contraseña de aplicación», Outlook o el SMTP de la institución) define antes de `docker compose up`: `SMTP_HOST=smtp.gmail.com SMTP_PORT=587 SMTP_STARTTLS=true SMTP_USER=tu@gmail.com SMTP_PASSWORD=<clave de aplicación> SMTP_FROM="SEDEGES <tu@gmail.com>"`. Sin `SMTP_HOST` (ejecución sin Docker) el enlace se escribe en la consola del backend.
- API: `POST /api/auth/forgot-password {"identifier": "..."}` y `POST /api/auth/reset-password {"token": "...", "new_password": "..."}`.

## Verificación de documentos (Document AI / OCR)

Cada archivo pasa por tres capas (`backend/app/services/`):

| Capa | Qué hace | Código |
|---|---|---|
| 1. Validación del archivo | Extensión permitida, **firma real del archivo** (un `.exe` renombrado a `.pdf` se rechaza), tamaño ≤ 10 MB, no vacío, imagen legible y de tamaño razonable, **PDF sin JavaScript/adjuntos**, texto sin binarios | `verification.validate_file` |
| 2. Lectura y análisis | OCR (Document AI → texto → PDF → Tesseract), clasifica el tipo de documento, extrae **CI, fecha de emisión, vencimiento y nombre con confianza por campo** (fechas numéricas y «15 de octubre de 2026»; tolera confusiones típicas del OCR como «C.l.») | `ocr.py`, `verification.analyze_text` |
| 3. Reglas del expediente | Tipo correcto (aviso «parece ser un certificado de domicilio»), campos requeridos, **vigencia**, fecha futura, documento caducado, confianza baja (global y por campo), **CI coherente entre documentos**, **mismo archivo repetido** en otro tipo u otro expediente | `requirements.py` |

Resultado por requisito: **cumple / revisar / falta**, con la lista de observaciones (problema, revisar, información). La plataforma **marca; el técnico decide**.

**Probarlo en la app:** ingresa como `tecnico` o `supervisor` → pestaña **Probar verificación**: eliges el tipo de documento, subes un archivo y ves el texto leído, los campos con su confianza, el tipo que la plataforma cree que es y las observaciones, **sin guardar nada** (`POST /api/documents/verify`). La subida real a un expediente (`POST /api/expedientes/{id}/documents`) usa exactamente las mismas reglas y guarda una instantánea de la verificación.

### Activar Google Document AI (opcional)

Está **apagado por defecto** (se usa el OCR local). Para activarlo crea un procesador en Google Cloud (Document OCR, o un Custom Extractor con entidades `numero_ci`, `fecha_documento`, `fecha_vencimiento`, `nombre`) y define:

```bash
DOCAI_ENABLED=true  DOCAI_PROJECT_ID=mi-proyecto  DOCAI_LOCATION=us  DOCAI_PROCESSOR_ID=abc123
DOCAI_ACCESS_TOKEN=$(gcloud auth print-access-token)   # o instala google-auth y usa credenciales por defecto
```

Si Document AI falla (red, cuota, credenciales) el sistema sigue con el OCR local. El adaptador está probado contra un servidor simulado, **no contra Google real**: requiere tu cuenta y un procesador. Los datos de niñez y familias son sensibles: antes de enviar documentos reales a un servicio en la nube hace falta base legal, convenio y revisión de protección de datos.

## Cuentas demo (contraseña `demo1234`)

| Usuario | Rol | Qué ve y qué puede hacer |
|---|---|---|
| `familia1` | Familia postulante | Solo SU expediente (FAM-006, incompleto): sube documentos y ve el semáforo |
| `familia2` | Familia postulante | Sin expediente aún: puede iniciarlo y subir documentos |
| `familia3` | Familia postulante | **Ejemplo de familia que ya cumplió todo** (FAM-002, expediente validado): ve perfiles de niñas y niños, usa filtros y puede manifestar interés |
| `tecnico` | Personal técnico | Audita expedientes, consulta REJAP, valida/descarta sugerencias de compatibilidad |
| `supervisor` | Supervisor | Lo anterior + **valida expedientes** + registro de accesos |
| `auditor` | Auditor | Solo lectura + registro de accesos |

### Matriz de permisos (se aplica en el servidor)

| Acción | Familia | Técnico | Supervisor | Auditor |
|---|---|---|---|---|
| Ver expedientes | Solo el suyo | Todos | Todos | Solo lectura |
| Subir documentos | Solo al suyo | Sí | Sí | No |
| Resultado REJAP | **No** (reservado) | Sí | Sí | Solo lectura |
| Validar expediente | No | No | Sí | No |
| Compatibilidad (menores) | **No** | Sí | Sí | Solo lectura |
| Perfiles de niñas/niños (vista limitada) | Solo con expediente **validado** | Sí (completo) | Sí (completo) | Solo lectura |
| Manifestar interés en un perfil | Solo con expediente validado | — | — | — |
| Ver intereses manifestados | No | Sí | Sí | Solo lectura |
| Decidir vinculación | No | Sí | Sí | No |
| Panel de eficiencia | No | Sí | Sí | Sí |
| Registro de accesos | No | No | Sí | Sí |

Una familia que intente abrir el expediente de otra recibe `404`; los recursos internos le responden `403`, y el intento queda en el registro de accesos. Cada rol también puede ver sus permisos dentro de la app, en la pestaña **Mi rol y permisos**.

> **Si ya habías ejecutado una versión anterior**, la base de datos cambió (nuevo rol y columna). Reiníciala una vez:
> - Docker: `docker compose down -v` y luego `docker compose up --build`
> - Sin Docker: borra el archivo `backend/sedeges_demo.db`
>
> (Esta versión agrega campos de perfil a las niñas y niños y la tabla de intereses, así que hay que reiniciar la base una vez más.)

## Guion sugerido para la demo

1. Abre http://localhost:5173: verás la **portada informativa** (cómo funciona, documentos requeridos, quién ve qué).
2. Pulsa **Soy una familia postulante** e ingresa como `familia1` (usa el ojito para ver la contraseña). Sube un documento y observa el semáforo. Fíjate en lo que **no** aparece: REJAP, otras familias, menores.
3. Cierra sesión. Ingresa como `tecnico`, abre el expediente de **FAM-006**, revisa lo que subió la familia y pulsa **Consultar REJAP** (cédula terminada en `9` → con antecedentes → *observado*).
4. Ingresa como `supervisor` y **valida** un expediente auditado (FAM-003, FAM-004, FAM-005).
5. Ve a **Compatibilidad**: ranking, porcentaje, "¿Por qué este puntaje?" y decisión humana con fundamento.
6. Ve a **Eficiencia** (tiempo manual vs. con plataforma) y al **Registro de accesos**.
7. Cambia de rol y visita **Mi rol y permisos** en cada uno para mostrar las restricciones.
8. Ingresa como `familia3` (expediente validado), abre **Niñas y niños**: prueba los filtros (edad, hermanos, necesidades, ciudad, intereses). Verás que los **mayores de 2 años** se destacan y aparecen primero en el orden «Recomendados». Abre un perfil y pulsa **Manifestar interés**.
9. Vuelve a entrar como `tecnico`: en **Compatibilidad**, al elegir ese perfil verás las familias que manifestaron interés (es informativo, no vincula).

> Los perfiles son sintéticos e ilustrados (no hay fotos). En un sistema real, mostrar perfiles de niñas, niños y adolescentes a familias exige revisión legal y ética (confidencialidad de NNA) y definir qué datos pueden mostrarse y cuándo.

## Arquitectura

Monolito modular por capas con **puertos y adaptadores** en las integraciones inestables:

```
React (SPA)  ──HTTP/JWT──►  FastAPI
                             ├─ routers/      (HTTP: validación, roles)
                             ├─ core/         (config, seguridad Zero-Trust)
                             ├─ services/     (reglas de negocio puras)
                             │    ├─ ocr.py          ◄─ puerto OcrEngine  (adaptadores: texto, PDF, Tesseract)
                             │    ├─ requirements.py     checklist Ley 548 (configurable)
                             │    ├─ rejap.py        ◄─ puerto RejapClient (adaptador: simulado)
                             │    └─ matching.py         vectores + compatibilidad explicable
                             └─ db/           (modelos, sesión; pgvector)
                                   │
                              PostgreSQL + pgvector
```

**Por qué esta arquitectura:** un solo despliegue (simple de demostrar y de operar para una entidad pública), con fronteras claras. Lo que cambiará (OCR, REJAP) está detrás de interfaces, así que migrar a Google Document AI o a la API real del REJAP no toca routers ni reglas.

## Qué es real y qué es simulado

| Real | Simulado / supuesto |
|---|---|
| Autenticación JWT, roles, registro de accesos | **REJAP**: cliente simulado (no existe API pública) |
| Subida de archivos con validación de firma, tamaño y contenido activo | **Datos**: familias, menores y expedientes sintéticos |
| OCR: PDF digital, TXT, Tesseract (imágenes y PDF escaneados) y verificación con reglas | **Document AI**: adaptador listo y probado con un servidor simulado; no probado contra Google real (necesita tu cuenta) |
| Esquema PostgreSQL, migración de columnas y restricciones | **Línea base manual (120 min)**: supuesto configurable; debe reemplazarse con el diagnóstico real del SEDEGES |
| Checklist, vigencias y estados del expediente | **Checklist y vigencias**: configuración de demostración; contrastar con la Ley 548 vigente y la normativa interna |
| Matching explicable con búsqueda pgvector | **Vectores**: perfil estructurado de 5 dimensiones (no embeddings de texto) |

## Siguientes pasos hacia un sistema real

- Integración real con REJAP/SIPASSE mediante convenio interinstitucional.
- OCR de escaneos con Document AI y revisión humana de baja confianza.
- Embeddings de texto de informes psicosociales (sentence-transformers multilingüe).
- MFA, rotación de tokens, cifrado de documentos en reposo, políticas de retención.
- Evaluación de sesgos del matching y comité de revisión ética antes de cualquier uso con datos reales.


## Bitácora, reportes y validaciones (actualización)

**Bitácora total (solo supervisor).** Cada petición a `/api/*` queda registrada (usuario, rol, IP, método, ruta, código de
respuesta, duración e ID de petición) junto con los eventos de negocio (LOGIN, LOGOUT, REGISTRO_RECHAZADO, DOCUMENTO_RECHAZADO,
REPORTE_EXPORTADO…). Nunca se guardan contraseñas, tokens, cuerpos de petición, *query strings* ni cédulas completas.
Solo el rol definido en `LOG_ROLES` (`app/core/security.py`, hoy: supervisor) puede verla o exportarla. En pantalla: filtros por texto,
usuario, acción, tipo, nivel y fechas, con paginación por cursor.

**Reportes (Excel y PDF).** Pestaña *Reportes*: expedientes, documentos, familias, niños, vinculaciones, intereses, eficiencia, usuarios
y bitácora; cada uno en `.xlsx` y `.pdf`, con filtro de período donde aplica. Además: *reporte general* (sirve de reporte mensual
eligiendo el mes) y *Ficha PDF* detallada por expediente. Usuarios y bitácora: solo supervisor. Cada descarga se registra.
API: `GET /api/reports`, `/api/reports/{seccion}?formato=xlsx|pdf&desde=&hasta=`, `/api/reports/general`, `/api/reports/expedientes/{id}/pdf`.

**Validaciones reforzadas.** Correo pedido una sola vez y único aunque se escriba distinto en Gmail (puntos y `+etiqueta`); nombres y ciudad
sin símbolos; usuarios reservados (admin, supervisor…); login sin distinguir mayúsculas; bloqueo por usuario **y** por IP (configurable con
`LOGIN_MAX_FAILURES` / `LOGIN_LOCKOUT_SECONDS`); tiempo de respuesta igual exista o no el usuario; registros simultáneos sin error 500;
contraseña que no contenga el usuario ni parte del correo; un menor no puede tener dos vinculaciones validadas; nombres de archivo largos.

**Bitácora legible y fechas válidas (segunda actualización).** Cada fila muestra *qué hizo* y una *descripción en español*
(«Apertura del expediente N.º 3: correcto», «Intentó descargar el reporte «usuarios» sin tener permiso»); el código y el detalle técnico
quedan en «Detalle técnico» y en el Excel. Las acciones sin sesión (ingreso fallido, recuperación) se muestran como **«Sin sesión»**;
el inicio de sesión, el registro y el cambio de contraseña correctos ya se atribuyen a la persona. Fechas de reportes y bitácora: formato
AAAA-MM-DD, fecha real del calendario, **nunca futuras** (hoy en hora de Bolivia) y «desde» no puede ser posterior a «hasta»; el servidor
responde 422 con un mensaje claro y la pantalla bloquea los botones.
