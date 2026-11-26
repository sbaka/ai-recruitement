
import smtplib
import ssl
import time
import uuid
import asyncio
from email.message import EmailMessage

import logging
import os


from pathlib import Path

from backend.repositories.DAL import connect
from backend.services.applications import roles

logger = logging.getLogger(__name__)


def deliver_acknowledgments():
    host = os.environ.get("SMTP_HOST")
    sender = os.environ.get("SMTP_FROM")
    if not host or not sender:
        return 0
    delivered = 0
    for _ in range(20):
        now = time.time()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT a.*, q.attempts FROM acknowledgments q
                JOIN applicants a ON a.id=q.applicant_id
                WHERE (q.state='pending' AND q.next_attempt<=?)
                   OR (q.state='sending' AND q.lease_until<?)
                ORDER BY a.created_at LIMIT 1""", (now, now)).fetchone()
            if not row:
                return delivered
            db.execute(
                "UPDATE acknowledgments SET state='sending', lease_until=?, attempts=attempts+1 WHERE applicant_id=?", (now + 600, row["id"]))
        try:
            mail = EmailMessage()
            mail["From"] = sender
            mail["To"] = row["email"]
            mail["Subject"] = "We received your application"
            mail["Message-ID"] = "<application-" + row["id"] + "@" + \
                os.environ.get("MAIL_MESSAGE_DOMAIN",
                               "applications.local") + ">"
            mail.set_content("Hi " + row["first_name"] + ",\n\nThank you for applying for " + roles().get(row["role_id"], row["role_id"]) +
                             ". We received your application. Our team will review it and contact you if there is a next step.\n\nApplication reference: " + row["id"] + "\n")
            mode = os.environ.get("SMTP_SECURITY", "starttls")
            if mode not in ("starttls", "ssl", "plain"):
                raise ValueError("Invalid SMTP_SECURITY")
            client = smtplib.SMTP_SSL if mode == "ssl" else smtplib.SMTP
            with client(host, int(os.environ.get("SMTP_PORT", "465" if mode == "ssl" else "587")), timeout=15) as smtp:
                if mode == "starttls":
                    smtp.starttls(context=ssl.create_default_context())
                if os.environ.get("SMTP_USERNAME"):
                    smtp.login(os.environ["SMTP_USERNAME"],
                               os.environ.get("SMTP_PASSWORD", ""))
                smtp.send_message(mail)
            with connect() as db:
                db.execute(
                    "UPDATE acknowledgments SET state='sent', sent_at=?, lease_until=0, last_error=NULL WHERE applicant_id=?", (time.time(), row["id"]))
            delivered += 1
        except Exception as exc:
            # Record only the exception class, never applicant data or SMTP secrets.
            with connect() as db:
                db.execute("UPDATE acknowledgments SET state='pending', next_attempt=?, lease_until=0, last_error=? WHERE applicant_id=?",
                           (time.time() + min(3600, 30 * 2 ** min(row["attempts"], 7)), type(exc).__name__, row["id"]))
            logger.warning(
                "Acknowledgment delivery deferred (%s)", type(exc).__name__)
    return delivered


async def acknowledgment_worker():
    while True:
        try:
            await asyncio.to_thread(deliver_acknowledgments)
        except Exception:
            logger.error("Acknowledgment worker failed; retrying next cycle")
        await asyncio.sleep(30)
