import os
import smtplib
import ssl
from email.message import EmailMessage


def send_email(to, subject, body):
    """Send through SMTP. Returns False (nothing sent) when SMTP is not configured: demo mode."""
    host = os.environ.get("SMTP_HOST")
    sender = os.environ.get("SMTP_FROM")
    if not host or not sender:
        return False
    mail = EmailMessage()
    mail["From"] = sender
    mail["To"] = to
    mail["Subject"] = subject
    mail.set_content(body)
    mode = os.environ.get("SMTP_SECURITY", "starttls")
    if mode not in ("starttls", "ssl", "plain"):
        raise ValueError("Invalid SMTP_SECURITY")
    client = smtplib.SMTP_SSL if mode == "ssl" else smtplib.SMTP
    with client(host, int(os.environ.get("SMTP_PORT", "465" if mode == "ssl" else "587")), timeout=15) as smtp:
        if mode == "starttls":
            smtp.starttls(context=ssl.create_default_context())
        if os.environ.get("SMTP_USERNAME"):
            smtp.login(os.environ["SMTP_USERNAME"], os.environ.get("SMTP_PASSWORD", ""))
        smtp.send_message(mail)
    return True
