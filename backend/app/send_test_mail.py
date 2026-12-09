"""Envía un correo de prueba con la configuración SMTP actual.

Uso (dentro del contenedor):  python -m app.send_test_mail destino@correo.com
Sirve para comprobar que la contraseña de aplicación y el SMTP funcionan antes de usar la recuperación.
"""
import sys

from app.core.config import settings
from app.services import mailer


def main() -> int:
    if len(sys.argv) != 2 or "@" not in sys.argv[1]:
        print("Uso: python -m app.send_test_mail destino@correo.com")
        return 2
    if not settings.smtp_host:
        print("SMTP_HOST no está configurado: no se puede enviar. Ejecuta configurar-correo.ps1.")
        return 1
    ok = mailer.send_mail(
        settings, sys.argv[1], "Prueba de correo · SEDEGES Adopciones",
        "Si lees este mensaje, el envío de correos de la plataforma funciona.",
    )
    print(f"Servidor SMTP: {settings.smtp_host}:{settings.smtp_port}")
    print("RESULTADO: enviado" if ok else "RESULTADO: FALLÓ (revisa el correo, la contraseña de aplicación y tu conexión)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
