"""Authenticated WordPress intake and a durable acknowledgment outbox."""
import asyncio
import base64
import binascii
import hmac
import io
import logging
import os
import re
import smtplib
import sqlite3
import ssl
import time
import uuid
import zipfile
from contextlib import asynccontextmanager, contextmanager, suppress
from email.message import EmailMessage
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, StrictBool, field_validator

logger = logging.getLogger(__name__)
MAX_CV = 5 * 1024 * 1024
MAX_BODY = 8 * 1024 * 1024
DEFAULT_ROLES = {"product-designer": "Product Designer", "frontend-engineer": "Frontend Engineer", "talent-partner": "Talent Partner"}


@contextmanager
def connect():
    path = Path(os.environ.get("DATABASE_PATH", str(Path(__file__).parent / "data" / "applications.sqlite3")))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS applicants (
            id TEXT PRIMARY KEY, email TEXT NOT NULL, role_id TEXT NOT NULL,
            first_name TEXT NOT NULL, last_name TEXT NOT NULL, phone TEXT NOT NULL,
            portfolio TEXT, message TEXT NOT NULL, source TEXT NOT NULL,
            consent_at REAL NOT NULL, created_at REAL NOT NULL,
            resume_name TEXT NOT NULL, resume_content BLOB NOT NULL,
            UNIQUE(email, role_id)
        );
        CREATE TABLE IF NOT EXISTS acknowledgments (
            applicant_id TEXT PRIMARY KEY REFERENCES applicants(id),
            state TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
            next_attempt REAL NOT NULL DEFAULT 0, lease_until REAL NOT NULL DEFAULT 0,
            sent_at REAL, last_error TEXT
        );
        """)


class Application(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    email: EmailStr = Field(max_length=254)
    role_id: str = Field(min_length=1, max_length=100)
    phone: str = Field(default="", max_length=40)
    portfolio: Optional[HttpUrl] = None
    message: str = Field(default="", max_length=3000)
    consent: StrictBool
    source: str = Field(default="wordpress", min_length=1, max_length=200)
    resume_name: str = Field(min_length=1, max_length=200)
    resume_base64: str = Field(min_length=1, max_length=6990508)

    @field_validator("first_name", "last_name", "phone", "resume_name", "source")
    @classmethod
    def no_control_characters(cls, value):
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("Control characters are not allowed")
        return value

    @field_validator("consent")
    @classmethod
    def consent_required(cls, value):
        if not value:
            raise ValueError("Consent is required")
        return value


def validate_resume(data):
    try:
        content = base64.b64decode(data.resume_base64, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(422, "CV must contain valid base64 data")
    if not content or len(content) > MAX_CV:
        raise HTTPException(422, "CV must be nonempty and no larger than 5 MB")
    name = data.resume_name
    if "/" in name or "\\" in name:
        raise HTTPException(422, "CV filename must not contain a path")
    suffix = Path(name).suffix.lower()
    valid = False
    if suffix == ".pdf":
        valid = content.startswith(b"%PDF-")
    elif suffix == ".doc":
        valid = content.startswith(bytes.fromhex("d0cf11e0a1b11ae1"))
    elif suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = set(archive.namelist())
                valid = "[Content_Types].xml" in names and "word/document.xml" in names
        except (zipfile.BadZipFile, ValueError):
            pass
    if not valid:
        raise HTTPException(422, "Choose a valid PDF, DOC, or DOCX document")
    return content


def roles():
    # Stable role IDs are shared with the WordPress form; titles may change.
    return DEFAULT_ROLES


def require_key(authorization: Optional[str] = Header(default=None)):
    key = os.environ.get("WORDPRESS_API_KEY", "")
    if len(key) < 32:
        raise HTTPException(503, "Application intake is not configured")
    if not authorization or not hmac.compare_digest(authorization, "Bearer " + key):
        raise HTTPException(401, "Invalid integration credentials")


def create_application(data):
    if data.role_id not in roles():
        raise HTTPException(422, "This role is not accepting applications")
    content = validate_resume(data)
    email = str(data.email).lower()
    applicant_id = str(uuid.uuid4())
    now = time.time()
    with connect() as db:
        # SQLite's write lock and unique constraint also cover concurrent retries.
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT id FROM applicants WHERE email=? AND role_id=?", (email, data.role_id)).fetchone()
        if existing:
            acknowledgment = db.execute("SELECT state FROM acknowledgments WHERE applicant_id=?", (existing["id"],)).fetchone()
            return {"status": "duplicate", "applicant_id": existing["id"], "acknowledgment": acknowledgment["state"]}
        db.execute("INSERT INTO applicants VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            applicant_id, email, data.role_id, data.first_name, data.last_name, data.phone,
            str(data.portfolio) if data.portfolio else None, data.message, data.source,
            now, now, data.resume_name, content,
        ))
        db.execute("INSERT INTO acknowledgments(applicant_id) VALUES (?)", (applicant_id,))
    return {"status": "created", "applicant_id": applicant_id, "acknowledgment": "pending"}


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
            db.execute("UPDATE acknowledgments SET state='sending', lease_until=?, attempts=attempts+1 WHERE applicant_id=?", (now + 600, row["id"]))
        try:
            mail = EmailMessage()
            mail["From"] = sender
            mail["To"] = row["email"]
            mail["Subject"] = "We received your application"
            mail["Message-ID"] = "<application-" + row["id"] + "@" + os.environ.get("MAIL_MESSAGE_DOMAIN", "applications.local") + ">"
            mail.set_content("Hi " + row["first_name"] + ",\n\nThank you for applying for " + roles().get(row["role_id"], row["role_id"]) + ". We received your application. Our team will review it and contact you if there is a next step.\n\nApplication reference: " + row["id"] + "\n")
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
            with connect() as db:
                db.execute("UPDATE acknowledgments SET state='sent', sent_at=?, lease_until=0, last_error=NULL WHERE applicant_id=?", (time.time(), row["id"]))
            delivered += 1
        except Exception as exc:
            # Record only the exception class, never applicant data or SMTP secrets.
            with connect() as db:
                db.execute("UPDATE acknowledgments SET state='pending', next_attempt=?, lease_until=0, last_error=? WHERE applicant_id=?", (time.time() + min(3600, 30 * 2 ** min(row["attempts"], 7)), type(exc).__name__, row["id"]))
            logger.warning("Acknowledgment delivery deferred (%s)", type(exc).__name__)
    return delivered


async def acknowledgment_worker():
    while True:
        try:
            await asyncio.to_thread(deliver_acknowledgments)
        except Exception:
            logger.error("Acknowledgment worker failed; retrying next cycle")
        await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(app):
    initialize()
    task = asyncio.create_task(acknowledgment_worker())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Recruitment intake", lifespan=lifespan)


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "POST":
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > MAX_BODY:
                return await JSONResponse({"detail": "Request exceeds 8 MB"}, status_code=413)(scope, receive, send)
            if not message.get("more_body", False):
                break
        consumed = False
        async def replay():
            nonlocal consumed
            if not consumed:
                consumed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()
        await self.app(scope, replay, send)


app.add_middleware(BodyLimit)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Do not echo CV contents or personal details in validation responses.
    return JSONResponse({"detail": [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]}, status_code=422)


@app.get("/")
def health():
    return {"status": "ok"}


@app.post("/api/applications", dependencies=[Depends(require_key)])
def submit_application(data: Application, response: Response):
    result = create_application(data)
    response.status_code = 201 if result["status"] == "created" else 200
    return result
