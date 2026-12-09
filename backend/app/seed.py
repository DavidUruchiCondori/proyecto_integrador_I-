"""Datos 100 % SINTÉTICOS para la demostración. No contienen personas reales."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import Child, Document, Expediente, Family, Role, User
from app.services.audit import recompute_status
from app.services.matching import refresh_embeddings
from app.services.requirements import (
    REQUIREMENT_BY_KEY,
    evaluate_expediente,
    extract_fields,
)

DEMO_PASSWORD = "demo1234"
DEMO_EMAIL_DOMAIN = "demo.sedeges.local"  # los correos de demostración llegan a Mailpit (http://localhost:8025)


def demo_email(username: str) -> str:
    return f"{username}@{DEMO_EMAIL_DOMAIN}"


def backfill_demo_emails(db: Session) -> None:
    """Bases creadas antes de existir la recuperación de contraseña: completa el correo de las cuentas demo."""
    demo_names = {u for u, _, _ in USERS} | {u for u, _ in FAMILY_ACCOUNTS}
    for user in db.scalars(select(User).where(User.email.is_(None), User.username.in_(demo_names))):
        user.email = demo_email(user.username)
    db.commit()

# usuario -> familia a la que pertenece
# familia3 ya cumplió todo: su expediente (FAM-002) está VALIDADO, así que ve los perfiles.
FAMILY_ACCOUNTS = [("familia1", "FAM-006"), ("familia2", "FAM-009"), ("familia3", "FAM-002")]

USERS = [
    ("tecnico", "Técnica Demo (Auditoría)", Role.tecnico),
    ("supervisor", "Supervisor Demo", Role.supervisor),
    ("auditor", "Auditor Demo (solo lectura)", Role.auditor),
]

# code, nombre, ciudad, edad_min, edad_max, hermanos, apertura_nec, años_exp, hijos, hogar, estab, genero
FAMILIES = [
    ("FAM-001", "Familia Mamani Quispe", "La Paz", 0, 5, False, 0, 0, False, 2, 2, "any"),
    ("FAM-002", "Familia Rojas Vargas", "Cochabamba", 4, 10, True, 1, 4, True, 4, 2, "any"),
    ("FAM-003", "Familia Choque Flores", "El Alto", 6, 12, False, 2, 6, True, 5, 1, "f"),
    ("FAM-004", "Familia Terrazas Peña", "Santa Cruz", 0, 3, False, 0, 1, False, 2, 2, "m"),
    ("FAM-005", "Familia Condori Arce", "Sucre", 8, 15, True, 2, 7, True, 5, 2, "any"),
    ("FAM-006", "Familia Salazar Rivero", "Tarija", 3, 8, False, 1, 2, False, 3, 2, "any"),
    ("FAM-007", "Familia Gutiérrez Mora", "Oruro", 5, 11, True, 1, 3, True, 4, 1, "any"),
    ("FAM-008", "Familia Vaca Suárez", "Santa Cruz", 2, 7, False, 0, 0, False, 2, 2, "f"),
    ("FAM-009", "Familia Ortuño Lijerón", "Tarija", 3, 9, False, 1, 1, False, 3, 2, "any"),  # sin expediente aún
]

# code, alias, edad, genero, hermanos, nec_especiales, exp_requerida, estabilidad, años_espera, ciudad, bio, intereses
CHILDREN = [
    ("NNA-101", "M.A.", 3, "f", False, 0, 0, 1, 1, "La Paz",
     "Alegre y curiosa. Le encanta cantar y que le lean cuentos antes de dormir.", "música, cuentos, juegos al aire libre"),
    ("NNA-102", "J.P.", 7, "m", True, 0, 1, 1, 3, "Cochabamba",
     "Forma un dúo inseparable con su hermana menor. Le gusta el fútbol y armar rompecabezas.", "fútbol, rompecabezas, dibujo"),
    ("NNA-103", "L.R.", 10, "f", False, 2, 2, 2, 5, "Santa Cruz",
     "Reservada al principio y muy cariñosa cuando toma confianza. Disfruta pintar y cuidar las plantas.", "pintura, plantas, lectura"),
    ("NNA-104", "C.T.", 5, "m", False, 1, 1, 1, 2, "Sucre",
     "Curioso y activo. Le fascinan los dinosaurios y los trenes.", "dinosaurios, trenes, bicicleta"),
    ("NNA-105", "S.V.", 13, "f", True, 1, 2, 2, 6, "Oruro",
     "Responsable y creativa. Sueña con ser veterinaria y cuida de sus hermanos.", "animales, baile, manualidades"),
    ("NNA-106", "D.G.", 2, "m", False, 0, 0, 0, 1, "Tarija",
     "Sonriente y tranquilo. Disfruta del agua y de las canciones infantiles.", "agua, canciones"),
    ("NNA-107", "R.M.", 1, "f", False, 0, 0, 0, 1, "Santa Cruz",
     "Pequeña observadora que se ríe con facilidad. Le encanta que le hablen y le canten.", "música, abrazos"),
    ("NNA-108", "A.Q.", 4, "f", False, 0, 0, 1, 2, "La Paz",
     "Muy sociable y conversadora. Le gusta disfrazarse y jugar a ser maestra.", "disfraces, juego simbólico, canto"),
    ("NNA-109", "T.C.", 6, "m", False, 0, 1, 1, 3, "El Alto",
     "Aficionado a los experimentos y a preguntar el porqué de todo. Tiene mucha energía.", "ciencia, bicicleta, construir"),
    ("NNA-110", "V.L.", 8, "f", True, 0, 1, 1, 4, "Cochabamba",
     "Cariñosa y protectora con su hermano. Le gusta la cocina y las manualidades.", "cocina, manualidades, baile"),
    ("NNA-111", "E.P.", 11, "m", False, 1, 1, 2, 5, "Cochabamba",
     "Deportista y compañero leal. Le gusta el básquet y los videojuegos de aventura.", "básquet, aventura, música"),
    ("NNA-112", "N.S.", 15, "f", False, 0, 1, 2, 7, "Sucre",
     "Madura, alegre y muy buena para escuchar. Disfruta la fotografía y leer novelas.", "fotografía, lectura, caminatas"),
]

# Expedientes de ejemplo: (código familia, estado a simular, tipos de documento a cargar,
#  CI sintética, antigüedad en días del documento con vigencia, minutos de auditoría, rejap)
FULL_DOCS = [
    "cedula_identidad",
    "certificado_matrimonio",
    "antecedentes_penales",
    "certificado_salud",
    "informe_socioeconomico",
    "certificado_domicilio",
]

SAMPLE_EXPEDIENTES = [
    ("FAM-001", FULL_DOCS, "6501234", 20, 38, "sin_antecedentes"),
    ("FAM-002", FULL_DOCS, "7012345", 15, 44, "sin_antecedentes"),
    ("FAM-003", FULL_DOCS, "5823456", 30, 52, "sin_antecedentes"),
    ("FAM-004", FULL_DOCS, "6934567", 10, 41, "sin_antecedentes"),
    ("FAM-005", FULL_DOCS, "6145678", 25, 47, "sin_antecedentes"),
    ("FAM-006", FULL_DOCS[:4], "7256789", 12, None, "pendiente"),  # incompleto
    ("FAM-007", FULL_DOCS, "6367899", 18, None, "con_antecedentes"),  # CI termina en 9
]


def synthetic_text(doc_type: str, family: Family, ci: str, issued: datetime) -> str:
    date_txt = issued.strftime("%d/%m/%Y")
    base = {
        "cedula_identidad": f"CÉDULA DE IDENTIDAD\nC.I. {ci}\nNombre: {family.display_name} (sintético)\nEmitida: {date_txt}",
        "certificado_matrimonio": f"CERTIFICADO DE MATRIMONIO\nContrayentes: {family.display_name} (sintético)\nFecha: {date_txt}",
        "antecedentes_penales": f"CERTIFICADO DE ANTECEDENTES PENALES REJAP\nC.I. {ci}\nEmisión: {date_txt}\nDocumento sintético de demostración.",
        "certificado_salud": f"CERTIFICADO DE SALUD FÍSICA Y MENTAL\nPaciente: {family.display_name} (sintético)\nMédico evaluador demo\nFecha: {date_txt}",
        "informe_socioeconomico": f"INFORME SOCIOECONÓMICO\nFamilia: {family.display_name} (sintético)\nIngresos estables declarados.\nFecha: {date_txt}",
        "certificado_domicilio": f"CERTIFICADO DE DOMICILIO\nResidencia verificada en {family.city} (sintético)\nFecha: {date_txt}",
    }
    return base[doc_type]


def seed(db: Session) -> None:
    if db.scalar(select(User).limit(1)) is not None:
        return  # ya sembrado

    for username, full_name, role in USERS:
        db.add(User(username=username, full_name=full_name, role=role, email=demo_email(username),
                    password_hash=hash_password(DEMO_PASSWORD)))

    for row in FAMILIES:
        code, name, city, amin, amax, sib, openness, exp, kids, size, stab, gender = row
        db.add(Family(code=code, display_name=name, city=city, pref_age_min=amin, pref_age_max=amax,
                      accepts_siblings=sib, special_needs_openness=openness, experience_years=exp,
                      has_children=kids, household_size=size, home_stability=stab, pref_gender=gender))

    for row in CHILDREN:
        code, alias, age, gender, sib, nec, exp_req, stab, years, city, bio, interests = row
        db.add(Child(code=code, alias=alias, age=age, gender=gender, has_sibling_group=sib,
                     special_needs_level=nec, needs_experienced_family=exp_req,
                     needs_stability=stab, years_institutionalized=years,
                     city=city, bio=bio, interests=interests))
    db.commit()

    families = {f.code: f for f in db.scalars(select(Family))}
    now = datetime.now(timezone.utc)

    # Cuentas de familias postulantes (cada una ve únicamente su propio expediente).
    for username, code in FAMILY_ACCOUNTS:
        fam = families[code]
        db.add(User(username=username, full_name=fam.display_name, role=Role.familia, email=demo_email(username),
                    password_hash=hash_password(DEMO_PASSWORD), family_id=fam.id))
    db.commit()

    for code, doc_types, ci, age_days, minutes, rejap in SAMPLE_EXPEDIENTES:
        family = families[code]
        started = now - timedelta(days=5)
        exp = Expediente(family_id=family.id, audit_started_at=started, manual_baseline_minutes=120)
        db.add(exp)
        db.flush()
        for dt in doc_types:
            issued = now - timedelta(days=age_days)
            text = synthetic_text(dt, family, ci, issued)
            req = REQUIREMENT_BY_KEY[dt]
            db.add(Document(expediente_id=exp.id, doc_type=dt, filename=f"{dt}_demo.txt",
                            stored_path="(sintético)", extracted_text=text,
                            extracted_fields=extract_fields(req, text), confidence=0.96,
                            ocr_engine="texto-plano", uploaded_by="seed"))
        db.flush()
        db.refresh(exp)
        exp.rejap_status = rejap
        if rejap != "pendiente":
            exp.rejap_checked_at = now
            exp.rejap_reference = f"SIM-REJAP-SEED-{code[-3:]}"
        recompute_status(exp, evaluate_expediente(exp.documents))
        if exp.status == "auditado" and minutes:
            exp.audit_completed_at = started + timedelta(minutes=minutes)
        if code in ("FAM-001", "FAM-002"):
            exp.status = "validado"
            exp.validated_by = "supervisor"
            exp.validated_at = now
    db.commit()
    refresh_embeddings(db)
