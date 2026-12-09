"""Envío de correo por SMTP (biblioteca estándar, sin dependencias).

- Con `SMTP_HOST` definido se envía de verdad (Mailpit en Docker, o Gmail/Outlook/SMTP institucional).
- Sin `SMTP_HOST` no se envía nada: el mensaje completo se escribe en el log del backend (modo desarrollo).
Los fallos de envío se registran pero NO se propagan: la respuesta pública no debe revelar si el correo existe.
"""
from __future__ import annotations

import html as html_lib
import logging
import smtplib
from email.message import EmailMessage
from typing import Any

log = logging.getLogger("sedeges.mailer")


def build_message(sender: str, to: str, subject: str, text: str, html: str | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


def send_mail(cfg: Any, to: str, subject: str, text: str, html: str | None = None) -> bool:
    """Envía un correo. Devuelve True si se entregó al servidor SMTP."""
    msg = build_message(cfg.smtp_from, to, subject, text, html)
    if not cfg.smtp_host:
        log.warning("SMTP no configurado; correo NO enviado. Para: %s\nAsunto: %s\n%s", to, subject, text)
        return False
    try:
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=15) as smtp:
            if cfg.smtp_starttls:
                smtp.starttls()
            if cfg.smtp_user:
                smtp.login(cfg.smtp_user, cfg.smtp_password)
            smtp.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException):
        log.exception("No se pudo enviar el correo a %s", to)
        return False


def reset_email(full_name: str, link: str, minutes: int) -> tuple[str, str, str]:
    """(asunto, texto, html) del correo de recuperación."""
    subject = "Recupera tu contraseña · SEDEGES Adopciones"
    text = (
        f"Hola {full_name},\n\n"
        "Recibimos una solicitud para crear una nueva contraseña en la plataforma de adopciones.\n\n"
        f"Abre este enlace (vale {minutes} minutos y solo se puede usar una vez):\n{link}\n\n"
        "Si no fuiste tú, ignora este mensaje: tu contraseña actual sigue funcionando.\n"
    )
    name = html_lib.escape(full_name)
    html = (
        f"<p>Hola {name},</p>"
        "<p>Recibimos una solicitud para crear una nueva contraseña en la plataforma de adopciones.</p>"
        f'<p><a href="{link}" style="background:#4f46e5;color:#fff;padding:10px 18px;border-radius:8px;'
        f'text-decoration:none">Crear nueva contraseña</a></p>'
        f"<p>El enlace vale {minutes} minutos y solo se puede usar una vez. Si el botón no funciona, copia esta dirección:<br>{link}</p>"
        "<p>Si no fuiste tú, ignora este mensaje: tu contraseña actual sigue funcionando.</p>"
    )
    return subject, text, html


def welcome_email(full_name: str, username: str, login_url: str) -> tuple[str, str, str]:
    """(asunto, texto, html) del correo de bienvenida tras registrarse."""
    subject = "Bienvenida/o · SEDEGES Adopciones"
    text = (
        f"Hola {full_name},\n\n"
        "Tu cuenta en la plataforma de adopciones fue creada.\n\n"
        f"Tu usuario es: {username}\n"
        f"Ingresa aquí: {login_url}\n\n"
        "Si algún día olvidas tu contraseña, usa «¿Olvidaste tu contraseña?» y te enviaremos un enlace a este correo.\n"
        "Si no fuiste tú quien se registró, ignora este mensaje.\n"
    )
    name = html_lib.escape(full_name)
    user = html_lib.escape(username)
    html = (
        f"<p>Hola {name},</p>"
        "<p>Tu cuenta en la plataforma de adopciones fue creada.</p>"
        f"<p>Tu usuario es: <strong>{user}</strong></p>"
        f'<p><a href="{login_url}" style="background:#4f46e5;color:#fff;padding:10px 18px;border-radius:8px;'
        'text-decoration:none">Ingresar a la plataforma</a></p>'
        "<p>Si algún día olvidas tu contraseña, usa «¿Olvidaste tu contraseña?» y te enviaremos un enlace a este correo.</p>"
        "<p>Si no fuiste tú quien se registró, ignora este mensaje.</p>"
    )
    return subject, text, html
