"""Servicio Externo 1: envío real de alertas clínicas vía Gmail (SMTP)."""
import smtplib
from email.message import EmailMessage
from typing import Any

from src.config import CLINICIAN_EMAIL, GMAIL_APP_PASSWORD, GMAIL_USER


def enviar_correo_alerta(
    asunto: str,
    cuerpo: str,
    destinatario: str | None = None,
    timeout: int = 15,
) -> dict[str, Any]:
    """Envía un correo electrónico real usando Gmail SMTP (SSL puerto 465)."""
    destino = (destinatario or CLINICIAN_EMAIL).strip()

    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        return {
            "ok": False,
            "error": "Faltan GMAIL_USER o GMAIL_APP_PASSWORD en el archivo .env.",
        }
    if not destino:
        return {
            "ok": False,
            "error": "No se especificó destinatario ni CLINICIAN_EMAIL en .env.",
        }

    msg = EmailMessage()
    msg["From"] = GMAIL_USER
    msg["To"] = destino
    msg["Subject"] = asunto.strip()
    msg.set_content(cuerpo.strip())

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=timeout) as smtp:
            smtp.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            smtp.send_message(msg)
        return {
            "ok": True,
            "destinatario": destino,
            "asunto": asunto.strip(),
            "mensaje": "Correo de alerta enviado correctamente vía Gmail SMTP.",
        }
    except smtplib.SMTPAuthenticationError:
        return {
            "ok": False,
            "error": "Error de autenticación SMTP: verifica tu GMAIL_APP_PASSWORD en .env.",
        }
    except (smtplib.SMTPException, OSError) as exc:
        return {
            "ok": False,
            "error": f"Falla de red o servidor SMTP: {exc}",
        }


if __name__ == "__main__":
    print("── Probando envío real por Gmail SMTP ──")
    res = enviar_correo_alerta(
        asunto="[RehabilitAg] Prueba de conexión SMTP (Fase 3)",
        cuerpo=(
            "Hola,\n\n"
            "Este es un correo de verificación del Servicio Externo 1 de RehabilitAg.\n"
            "Si ves este mensaje en tu bandeja, la integración con Gmail SMTP funciona correctamente."
        ),
    )
    print(res)