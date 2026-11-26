import base64
import binascii
import zipfile
import io
import time
import uuid
import logging

from pathlib import Path
from fastapi import HTTPException


from backend.repositories.DAL import connect, initialize
from backend.repositories.consts import DEFAULT_ROLES, MAX_CV

logger = logging.getLogger(__name__)


def roles():
    # Stable role IDs are shared with the WordPress form; titles may change.
    return DEFAULT_ROLES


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
        existing = db.execute(
            "SELECT id FROM applicants WHERE email=? AND role_id=?", (email, data.role_id)).fetchone()
        if existing:
            acknowledgment = db.execute(
                "SELECT state FROM acknowledgments WHERE applicant_id=?", (existing["id"],)).fetchone()
            return {"status": "duplicate", "applicant_id": existing["id"], "acknowledgment": acknowledgment["state"]}
        db.execute("INSERT INTO applicants VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            applicant_id, email, data.role_id, data.first_name, data.last_name, data.phone,
            str(data.portfolio) if data.portfolio else None, data.message, data.source,
            now, now, data.resume_name, content,
        ))
        db.execute(
            "INSERT INTO acknowledgments(applicant_id) VALUES (?)", (applicant_id,))
    return {"status": "created", "applicant_id": applicant_id, "acknowledgment": "pending"}


def get_applications():
    with connect() as db:
        db.execute("BEGIN")
        applications = db.execute("SELECT * FROM applications")
    return {"applications": applications}
