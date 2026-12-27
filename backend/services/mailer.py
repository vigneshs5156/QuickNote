"""Sending email (password reset codes) over SMTP.

Set SMTP_HOST to send for real: any provider works (Gmail or Google Workspace with an app password, Zoho, Amazon
SES, Brevo, a company mail server). Without SMTP_HOST nothing is sent and the message is written to the server
log instead, which is handy on a developer's machine but means nobody can reset a password on a live server.
"""

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

log = logging.getLogger("quicknote.mail")


def mail_configured() -> bool:
    return bool(os.getenv("SMTP_HOST", "").strip())


def send_email(to: str, subject: str, body: str) -> None:
    """Send a plain-text email. Errors are logged, not raised: this runs after the response has gone."""
    if not mail_configured():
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
    except (OSError, smtplib.SMTPException):
        log.exception("Could not send email to %s (%s)", to, subject)
