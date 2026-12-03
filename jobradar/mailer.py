from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465


def send_email(
    sender: str,
    app_password: str,
    recipient: str,
    subject: str,
    text: str,
    html: str,
    host: str = SMTP_HOST,
    port: int = SMTP_PORT,
) -> None:
    message = EmailMessage()
    message["From"] = f"Job Radar <{sender}>"
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(text)
    message.add_alternative(html, subtype="html")

    with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=60) as server:
        server.login(sender, app_password)
        server.send_message(message)
