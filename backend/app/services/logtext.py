"""Texto legible (en español) para la bitácora.

En la base se guardan códigos (LOGIN_FALLIDO, «expediente=3 tipo=cedula_identidad») que sirven para filtrar y auditar, pero no
para leer. Estas funciones los traducen al momento de mostrarlos, así también se entienden los registros antiguos.
Lógica pura: sin base de datos ni HTTP.
"""
from __future__ import annotations

import re
from typing import Any

from app.services.requirements import REQUIREMENT_BY_KEY

ACTION_LABELS: dict[str, str] = {
    "PETICION_HTTP": "Petición al sistema",
    "LOGIN": "Inicio de sesión",
    "LOGOUT": "Cierre de sesión",
    "LOGIN_FALLIDO": "Intento de ingreso fallido",
    "LOGIN_BLOQUEADO": "Ingreso bloqueado",
    "REGISTRO": "Cuenta de familia creada",
    "REGISTRO_RECHAZADO": "Registro rechazado",
    "RECUPERACION_SOLICITADA": "Recuperación de contraseña solicitada",
    "RECUPERACION_SIN_CUENTA": "Recuperación sin cuenta asociada",
    "RECUPERACION_FALLIDA": "Recuperación de contraseña fallida",
    "RECUPERACION_COMPLETADA": "Contraseña cambiada",
    "ACCESO_DENEGADO": "Acceso denegado",
    "EXPEDIENTE_CREADO": "Expediente creado",
    "EXPEDIENTE_CONSULTADO": "Expediente consultado",
    "EXPEDIENTE_VALIDADO": "Expediente validado",
    "DOCUMENTO_CARGADO": "Documento cargado",
    "DOCUMENTO_RECHAZADO": "Documento rechazado",
    "DOCUMENTO_PREVERIFICADO": "Documento pre-verificado",
    "REJAP_CONSULTADO": "Consulta REJAP",
    "MATCHING_CONSULTADO": "Compatibilidad consultada",
    "MATCH_VALIDADA": "Vinculación validada",
    "MATCH_DESCARTADA": "Vinculación descartada",
    "MATCH_RECHAZADO": "Vinculación rechazada",
    "PERFILES_CONSULTADOS": "Perfiles consultados por una familia",
    "INTERES_MANIFESTADO": "Interés manifestado",
    "BITACORA_CONSULTADA": "Bitácora consultada",
    "REPORTE_EXPORTADO": "Reporte descargado",
    "IDV_SESION_INICIADA": "Verificación de identidad enviada",
    "IDV_DECISION": "Decisión de verificación de identidad",
    "IDV_WEBHOOK_PROCESADO": "Resultado de verificación recibido (webhook)",
    "IDV_WEBHOOK_RECHAZADO": "Webhook de verificación rechazado",
    "IDV_EVIDENCIA_CONSULTADA": "Evidencia de verificación consultada",
}

_SECTIONS = {
    "expedientes": "expedientes", "documentos": "documentos", "familias": "familias", "ninos": "niños y niñas",
    "vinculaciones": "vinculaciones", "intereses": "intereses de familias", "eficiencia": "eficiencia",
    "usuarios": "usuarios", "bitacora": "bitácora", "general": "informe general", "expediente": "ficha de un expediente",
}
_REJAP = {"sin_antecedentes": "sin antecedentes", "con_antecedentes": "con antecedentes", "no_disponible": "servicio no disponible",
          "pendiente": "pendiente"}
_REQ_STATE = {"cumple": "cumple", "revisar": "requiere revisión", "falta": "falta"}
_FMT = {"xlsx": "Excel", "pdf": "PDF"}
_KEY = re.compile(r"(?:^|\s)([a-z_ñ]+)=")


def action_label(action: str) -> str:
    return ACTION_LABELS.get(action, action.replace("_", " ").capitalize())


def parse_kv(detail: str) -> dict[str, str]:
    """«expediente=3 tipo=cedula motivo=texto libre» → {'expediente': '3', 'tipo': 'cedula', 'motivo': 'texto libre'}."""
    found = list(_KEY.finditer(detail or ""))
    out: dict[str, str] = {}
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(detail)
        out[m.group(1)] = detail[m.end():end].strip(" ,")
    return out


def _doc(key: str | None) -> str:
    if not key:
        return "documento"
    req = REQUIREMENT_BY_KEY.get(key)
    return f"«{req.label}»" if req else f"«{key}»"


def describe_event(action: str, detail: str) -> str:
    kv = parse_kv(detail)
    g = lambda k, d="—": kv.get(k) or d  # noqa: E731
    exp = f"N.º {g('expediente')}"
    match action:
        case "LOGIN":
            return "Ingresó al sistema correctamente."
        case "LOGOUT":
            return "Cerró su sesión."
        case "LOGIN_FALLIDO":
            return f"Alguien intentó ingresar con el usuario «{g('usuario')}»: usuario o contraseña incorrectos."
        case "LOGIN_BLOQUEADO":
            return f"El ingreso con el usuario «{g('usuario')}» está bloqueado unos minutos por demasiados intentos fallidos."
        case "REGISTRO":
            return f"Creó su cuenta de familia ({g('familia')}) con el correo {g('correo')}."
        case "REGISTRO_RECHAZADO":
            return f"No se creó la cuenta: {detail or 'datos no válidos'}."
        case "RECUPERACION_SOLICITADA":
            return f"Pidió recuperar su contraseña; el enlace se envió a {g('correo')}."
        case "RECUPERACION_SIN_CUENTA":
            return f"Se pidió recuperar la contraseña de «{g('dato')}», pero no hay una cuenta activa con ese dato."
        case "RECUPERACION_FALLIDA":
            return "Se intentó cambiar la contraseña con un enlace inválido, ya usado o vencido."
        case "RECUPERACION_COMPLETADA":
            return "Cambió su contraseña usando el enlace recibido por correo."
        case "ACCESO_DENEGADO":
            if "reporte" in kv:
                return f"Intentó descargar el reporte «{kv['reporte']}» sin tener permiso."
            m = re.match(r"^(GET|POST|PUT|PATCH|DELETE) (\S+)$", detail or "")
            if m:
                return f"Intentó usar «{m.group(1)} {m.group(2)}» sin tener permiso para su rol."
            return f"Intentó acceder a algo sin permiso ({detail})." if detail else "Intentó acceder sin tener permiso."
        case "EXPEDIENTE_CREADO":
            return f"Abrió el expediente {exp} de la familia {g('familia')}."
        case "EXPEDIENTE_CONSULTADO":
            return f"Abrió el expediente {exp}."
        case "EXPEDIENTE_VALIDADO":
            return f"Validó el expediente {exp}: queda cerrado y habilita a la familia."
        case "DOCUMENTO_CARGADO":
            return f"Subió {_doc(kv.get('tipo'))} al expediente {exp} (lectura: {g('motor')})."
        case "DOCUMENTO_RECHAZADO":
            where = f"al expediente {exp}" if "expediente" in kv else "en la pre-verificación"
            return f"Se rechazó un archivo ({_doc(kv.get('tipo'))}) {where}: {g('motivo', 'motivo no indicado')}."
        case "DOCUMENTO_PREVERIFICADO":
            return (f"Probó un archivo como {_doc(kv.get('tipo'))} sin guardarlo "
                    f"(resultado: {_REQ_STATE.get(kv.get('estado', ''), g('estado'))}).")
        case "REJAP_CONSULTADO":
            return (f"Consultó el REJAP (simulado) del expediente {exp}: "
                    f"{_REJAP.get(kv.get('resultado', ''), g('resultado'))}. Cédula {g('ci')}.")
        case "MATCHING_CONSULTADO":
            return f"Revisó la compatibilidad del menor {g('menor')}: {g('candidatas')} familias candidatas."
        case "MATCH_VALIDADA":
            return f"Validó la vinculación del menor {g('menor')} con la familia {g('familia')}."
        case "MATCH_DESCARTADA":
            return f"Descartó la sugerencia de vincular al menor {g('menor')} con la familia {g('familia')}."
        case "MATCH_RECHAZADO":
            return f"No se pudo validar: el menor {g('menor')} ya tiene una vinculación validada."
        case "PERFILES_CONSULTADOS":
            base = f"La familia {g('familia')} consultó {g('perfiles')} perfiles de niñas y niños"
            # Registros previos a la selección asistida no traen «sugeridos=».
            return base + (f"; la selección asistida sugirió {kv['sugeridos']}." if "sugeridos" in kv else ".")
        case "INTERES_MANIFESTADO":
            return f"La familia {g('familia')} manifestó interés en el perfil {g('perfil')}."
        case "BITACORA_CONSULTADA":
            filtros = kv.get("filtros", "{}")
            return "Consultó la bitácora" + (" sin filtros." if filtros in ("{}", "") else " con filtros aplicados.")
        case "REPORTE_EXPORTADO":
            sec = _SECTIONS.get(kv.get("seccion", ""), g("seccion"))
            extra = []
            if "expediente" in kv:
                extra.append(f"expediente N.º {kv['expediente']}")
            if "filas" in kv:
                extra.append(f"{kv['filas']} filas")
            if "periodo" in kv:
                extra.append(f"período: {kv['periodo']}")
            tail = f" ({'; '.join(extra)})" if extra else ""
            return f"Descargó el reporte de {sec} en {_FMT.get(kv.get('formato', ''), g('formato'))}{tail}."
        case "IDV_SESION_INICIADA":
            return "Envió anverso, reverso y prueba de vida para verificar su identidad."
        case "IDV_DECISION":
            if g("estado") == "approved":
                return f"Aprobó la verificación de identidad de la sesión {g('sesion')}: la cuenta queda verificada."
            return f"Rechazó la verificación de identidad de la sesión {g('sesion')}: la persona puede repetirla."
        case "IDV_WEBHOOK_PROCESADO":
            return f"El proveedor de verificación reportó «{g('estado')}» para la sesión {g('sesion')}."
        case "IDV_WEBHOOK_RECHAZADO":
            return f"Se descartó un webhook con {g('motivo', 'problema')}: posible intento de suplantación."
        case "IDV_EVIDENCIA_CONSULTADA":
            return f"Abrió la evidencia ({g('pieza')}) de la verificación de identidad {g('sesion')}."
        case _:
            return detail or "—"


# (método, patrón de ruta, frase). {1}, {2}… son los grupos de la expresión regular.
_HTTP_RULES: list[tuple[str, str, str]] = [
    ("POST", r"/api/auth/login", "Inicio de sesión"),
    ("POST", r"/api/auth/logout", "Cierre de sesión"),
    ("POST", r"/api/auth/register", "Creación de cuenta de familia"),
    ("POST", r"/api/auth/forgot-password", "Solicitud de recuperación de contraseña"),
    ("POST", r"/api/auth/reset-password", "Cambio de contraseña con enlace"),
    ("GET", r"/api/auth/me", "Verificación de la sesión"),
    ("GET", r"/api/public/requirements", "Consulta pública de requisitos"),
    ("GET", r"/api/requirements", "Consulta de requisitos"),
    ("GET", r"/api/expedientes", "Consulta de la lista de expedientes"),
    ("POST", r"/api/expedientes", "Creación de un expediente"),
    ("GET", r"/api/expedientes/(\d+)", "Apertura del expediente N.º {1}"),
    ("POST", r"/api/expedientes/(\d+)/documents", "Subida de un documento al expediente N.º {1}"),
    ("POST", r"/api/expedientes/(\d+)/rejap", "Consulta REJAP del expediente N.º {1}"),
    ("POST", r"/api/expedientes/(\d+)/validate", "Validación del expediente N.º {1}"),
    ("POST", r"/api/documents/verify", "Pre-verificación de un documento"),
    ("POST", r"/api/idv/sessions", "Inicio de una verificación de identidad"),
    ("GET", r"/api/idv/status", "Consulta del estado de verificación de identidad"),
    ("POST", r"/api/idv/webhook", "Webhook del proveedor de verificación"),
    ("GET", r"/api/idv/sessions", "Consulta de verificaciones de identidad"),
    ("GET", r"/api/idv/sessions/([^/]+)/artifacts/([a-z]+)", "Consulta de evidencia de verificación ({2})"),
    ("POST", r"/api/idv/sessions/([^/]+)/decision", "Decisión de una verificación de identidad"),
    ("GET", r"/api/families", "Consulta de la lista de familias"),
    ("GET", r"/api/children", "Consulta de perfiles de niñas y niños"),
    ("GET", r"/api/children/(\d+)/matches", "Consulta de compatibilidad (menor {1})"),
    ("POST", r"/api/matches/decision", "Registro de una decisión de vinculación"),
    ("GET", r"/api/matches/decisions", "Consulta de decisiones de vinculación"),
    ("GET", r"/api/interests", "Consulta de interés de familias"),
    ("GET", r"/api/metrics", "Consulta del panel de eficiencia"),
    ("GET", r"/api/family/status", "Consulta del acceso a perfiles (familia)"),
    ("GET", r"/api/family/preferences", "Consulta del perfil de preferencias (familia)"),
    ("GET", r"/api/family/children", "Consulta de la selección asistida por IA (familia)"),
    ("POST", r"/api/family/children/([^/]+)/interest", "Interés manifestado en el perfil {1}"),
    ("GET", r"/api/reports", "Consulta del catálogo de reportes"),
    ("GET", r"/api/reports/general", "Descarga del reporte general"),
    ("GET", r"/api/reports/expedientes/(\d+)/pdf", "Descarga de la ficha PDF del expediente N.º {1}"),
    ("GET", r"/api/reports/([a-z]+)", "Descarga del reporte de {1}"),
]


def _result(status: int | None, path: str) -> str:
    if status is None:
        return "sin respuesta"
    if status < 300:
        return "correcto"
    if status == 401:
        return "usuario o contraseña incorrectos" if path.endswith("/auth/login") else "rechazado: no hay una sesión válida"
    if status == 403:
        return "rechazado: sin permiso para esta operación"
    if status == 404:
        return "no encontrado"
    if status == 409:
        return "rechazado: choca con el estado actual de los datos"
    if status in (413, 415, 422):
        return "rechazado: datos no válidos"
    if status == 429:
        return "rechazado: demasiados intentos, hay que esperar"
    if status >= 500:
        return "error del servidor"
    return f"código {status}"


def http_phrase(method: str | None, path: str | None) -> str:
    method, path = method or "?", path or "?"
    for m, pattern, phrase in _HTTP_RULES:
        if m == method:
            hit = re.fullmatch(pattern, path)
            if hit:
                text = phrase
                for i, grp in enumerate(hit.groups(), 1):
                    text = text.replace("{%d}" % i, _SECTIONS.get(grp, grp) if "reporte" in phrase else grp)
                return text
    return f"Petición {method} a {path}"


def title(row: Any) -> str:
    """Título corto de la fila (lo que hizo la persona)."""
    if row.category == "http":
        return http_phrase(row.method, row.path)
    return action_label(row.action)


def describe(row: Any) -> str:
    """Frase completa y legible de la fila."""
    if row.category == "http":
        return f"{http_phrase(row.method, row.path)}: {_result(row.status_code, row.path or '')}."
    return describe_event(row.action, row.detail or "")


def actor(username: str) -> str:
    return "Sin sesión" if username == "anonimo" else username
