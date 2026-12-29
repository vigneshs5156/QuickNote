"""Sending email (password reset codes) over SMTP.

Set SMTP_HOST to send for real: any provider works (Gmail or Google Workspace with an app password, Zoho, Amazon
SES, Brevo, a company mail server). In production recovery codes must never appear in server logs.
"""

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

log = logging.getLogger("quicknote.mail")


def mail_configured() -> bool:
    return bool(os.getenv("SMTP_HOST", "").strip())


def production_mail() -> bool:
    return bool(os.getenv("K_SERVICE")) or os.getenv("APP_ENV", "development").lower() == "production"


def validate_mail_config() -> None:
    """Fail fast on an incomplete or unencrypted production email configuration."""
    if not mail_configured():
        if production_mail():
            log.warning("SMTP_HOST is missing. Password reset emails are disabled until SMTP is configured.")
        return
    security = os.getenv("SMTP_SECURITY", "starttls").strip().lower()
    if security not in {"starttls", "ssl", "none"} or (production_mail() and security == "none"):
        raise RuntimeError("Use SMTP_SECURITY=starttls or ssl for production email.")
    port = int(os.getenv("SMTP_PORT", "465" if security == "ssl" else "587"))
    if not 1 <= port <= 65535 or (production_mail() and port == 25):
        raise RuntimeError("Configure a valid SMTP port (587 or 465 for hosted email).")
    username = os.getenv("SMTP_USERNAME", "").strip()
    if not (os.getenv("SMTP_FROM", "").strip() or username):
        raise RuntimeError("Configure SMTP_FROM or SMTP_USERNAME for the sender.")
    if username and not os.getenv("SMTP_PASSWORD"):
        raise RuntimeError("SMTP_PASSWORD is required when SMTP_USERNAME is configured.")


def send_email(to: str, subject: str, body: str) -> None:
    """Send a plain-text email. Errors are logged, not raised: this runs after the response has gone."""
    if not mail_configured():
        if production_mail():
            log.warning("Password reset email could not be sent because SMTP_HOST is not configured.")
        else:
            log.warning("SMTP_HOST is not set, so this email was not sent. To %s: %s\n%s", to, subject, body)
        return
    host = os.getenv("SMTP_HOST", "").strip()
    security = os.getenv("SMTP_SECURITY", "starttls").strip().lower()  # starttls | ssl | none
    port = int(os.getenv("SMTP_PORT", "465" if security == "ssl" else "587"))
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    sender = os.getenv("SMTP_FROM", "").strip() or username

    message = EmailMessage()
    message["From"] = sender
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        context = ssl.create_default_context()
        if security == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=20, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=20)
        with server:
            if security == "starttls":
                server.starttls(context=context)
            if username:
                server.login(username, password)
            server.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        log.error("SMTP delivery failed for %s (%s)", subject, type(error).__name__)
