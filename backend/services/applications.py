import base64
import binascii
import io
import json
import logging
import time
import uuid
import zipfile
from pathlib import Path

from fastapi import HTTPException

from backend.repositories.DAL import connect
from backend.repositories.consts import MAX_CV
from backend.services.cv import extract_text
from backend.services.emailing import send_email
from backend.services.settings import is_on
from backend.services.ai_errors import describe_error
from backend.services.scoring import application_scoring, message_assessment
from backend.services.workflows import run_workflows

logger = logging.getLogger(__name__)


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


def deliver(message_id, to, subject, body):
    """Send one message by email. The message is only marked failed if SMTP is configured and breaks."""
    try:
        send_email(to, subject, body)
        return True
    except Exception as exc:
        # Log the exception class only, never applicant data or SMTP secrets.
        logger.warning("Email delivery failed (%s)", type(exc).__name__)
        with connect() as db:
            db.execute("UPDATE messages SET status='failed', sent_at=NULL WHERE id=?", (message_id,))
        return False


def create_application(data):
    content = validate_resume(data)
    email = str(data.email).lower()
    now = time.time()
    application_id = str(uuid.uuid4())
    ack_id = str(uuid.uuid4())
    with connect() as db:
        # SQLite's write lock and unique constraints also cover concurrent retries.
        db.execute("BEGIN IMMEDIATE")
        job = db.execute("SELECT title FROM job_postings WHERE id=? AND status='open'", (data.role_id,)).fetchone()
        if not job:
            raise HTTPException(422, "This role is not accepting applications")
        applicant = db.execute("SELECT id FROM applicants WHERE email=?", (email,)).fetchone()
        if applicant:
            applicant_id = applicant["id"]
        else:
            applicant_id = str(uuid.uuid4())
            db.execute("INSERT INTO applicants(id, first_name, last_name, email, phone, created_at) VALUES (?,?,?,?,?,?)",
                       (applicant_id, data.first_name, data.last_name, email, data.phone, now))
        existing = db.execute("SELECT id FROM applications WHERE applicant_id=? AND job_posting_id=?",
                              (applicant_id, data.role_id)).fetchone()
        if existing:
            return {"status": "duplicate", "applicant_id": applicant_id, "application_id": existing["id"], "acknowledgment": "sent"}
        # The application is saved first. The AI draft happens later, so an AI outage never loses an application.
        # The review and the CV insights are queued as separate jobs ('insights_status' starts pending
        # here, 'review_status' by its column default), so neither can block the other.
        db.execute("""INSERT INTO applications(id, applicant_id, job_posting_id, cv_name, cv_file, cv_text, message,
                      portfolio, consent_at, source, created_at, insights_status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (
            application_id, applicant_id, data.role_id, data.resume_name, content,
            extract_text(data.resume_name, content), data.message,
            str(data.portfolio) if data.portfolio else None, now, data.source, now, "pending"))
        subject = "We received your application"
        body = ("Hi " + data.first_name + ",\n\nThank you for applying for " + job["title"] +
                ". We received your application. Our team will review it and contact you if there is a next step.\n\n"
                "Application reference: " + application_id + "\n")
        db.execute("""INSERT INTO messages(id, application_id, direction, type, subject, body, status, created_at, sent_at)
                      VALUES (?,?,?,?,?,?,?,?,?)""", (ack_id, application_id, "out", "ack", subject, body, "sent", now, now))
    # A fixed template, not AI: the applicant gets a confirmation even when the AI is off.
    deliver(ack_id, email, subject, body)
    run_workflows(application_id, "application_received")
    return {"status": "created", "applicant_id": applicant_id, "application_id": application_id, "acknowledgment": "sent"}


def get_applications():
    with connect() as db:
        rows = db.execute("""SELECT a.id, a.hr_flag_reason, a.status, a.created_at, a.ai_category, a.match_score, a.last_error, a.source, a.message_review_status, a.message_review_score, a.message, a.review_status, a.reply_status,
                p.first_name, p.last_name, p.email, j.title AS job_title
            FROM applications a
            JOIN applicants p ON p.id=a.applicant_id
            JOIN job_postings j ON j.id=a.job_posting_id
            WHERE (? OR a.source != 'demo-seed')
            ORDER BY a.created_at DESC""", (is_on(db, "show_demo_data"),)).fetchall()
    applications = []
    for row in rows:
        item = dict(row)
        item["scoring"] = application_scoring(item)
        item["message_review_status"], _ = message_assessment(item["message"], item["message_review_status"], item["message_review_score"])
        item.pop("message")
        item.pop("message_review_score")
        applications.append(item)
    return {"applications": applications}


def get_application(application_id):
    with connect() as db:
        row = db.execute("""SELECT a.id, a.hr_flag_reason, a.status, a.created_at, a.cv_name, a.message, a.portfolio, a.source,
                a.ai_summary, a.ai_category, a.match_score, a.match_evidence, a.cv_insights, a.ai_attempts, a.last_error, a.next_ai_attempt_at, a.message_review_status, a.message_review_reason, a.message_review_score, a.review_status, a.reply_status, a.reply_attempts, a.reply_error, a.insights_status, a.insights_attempts, a.insights_error,
                p.id AS applicant_id, p.first_name, p.last_name, p.email, p.phone, p.opted_out,
                j.title AS job_title
            FROM applications a
            JOIN applicants p ON p.id=a.applicant_id
            JOIN job_postings j ON j.id=a.job_posting_id
            WHERE a.id=?""", (application_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Application not found")
        messages = db.execute("""SELECT id, direction, type, subject, body, status, generated_by_ai, created_at, sent_at
            FROM messages WHERE application_id=? ORDER BY created_at, rowid""", (application_id,)).fetchall()
    result = dict(row)
    result["cv_insights"] = json.loads(result["cv_insights"]) if result["cv_insights"] else None
    result["opted_out"] = bool(result["opted_out"])
    result["scoring"] = application_scoring(result)
    effective_status, effective_score = message_assessment(result["message"], result["message_review_status"], result["message_review_score"])
    inconsistent_message = bool(result["message"].strip()) and result["message_review_status"] == "not_provided"
    result["message_review_status"] = effective_status
    result["message_review"] = {"status": effective_status, "flagged": effective_status == "needs_review",
        "score": effective_score,
        "inconsistent": inconsistent_message,
        "reason": "Message assessment needs review" if inconsistent_message else "AI flagged this message for review" if effective_status == "needs_review" else None,
        "explanation": result["message_review_reason"] or None}
    result["ai_error"] = describe_error(result["last_error"], result["status"], result["ai_attempts"], result["next_ai_attempt_at"])
    result["reply_ai_error"] = describe_error(result["reply_error"], "failed", result["reply_attempts"])
    result["insights_ai_error"] = describe_error(result["insights_error"], "failed", result["insights_attempts"])
    result["messages"] = [dict(message, generated_by_ai=bool(message["generated_by_ai"])) for message in messages]
    return result


def approve_reply(application_id, body):
    """A human approved the reply. Sending rules are checked here, right before sending."""
    now = time.time()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT p.email, p.opted_out, a.reply_status FROM applications a
            JOIN applicants p ON p.id=a.applicant_id WHERE a.id=?""", (application_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Application not found")
        if row["reply_status"] in ("pending", "running"):
            raise HTTPException(409, "A new reply is being generated. Wait before approving it.")
        reply = db.execute("""SELECT id, subject FROM messages WHERE application_id=? AND type='reply'
            AND status IN ('draft','held','failed') ORDER BY created_at DESC, rowid DESC LIMIT 1""", (application_id,)).fetchone()
        if not reply:
            raise HTTPException(409, "There is no reply waiting for approval")
        reason = None
        if row["opted_out"]:
            reason = "Applicant opted out of messages"
        elif is_on(db, "automation_paused"):
            reason = "Sending is paused"
        if reason:
            db.execute("UPDATE messages SET body=?, status='held' WHERE id=?", (body, reply["id"]))
            db.execute("UPDATE applications SET status='approved' WHERE id=?", (application_id,))
            return {"status": "held", "reason": reason}
        db.execute("UPDATE messages SET body=?, status='sent', sent_at=? WHERE id=?", (body, now, reply["id"]))
        db.execute("UPDATE applications SET status='sent', reply_status='sent' WHERE id=?", (application_id,))
    if not deliver(reply["id"], row["email"], reply["subject"], body):
        with connect() as db:
            db.execute("UPDATE applications SET status='approved', reply_status='completed' WHERE id=?", (application_id,))
        return {"status": "failed", "reason": "Email delivery failed"}
    return {"status": "sent"}


def regenerate(application_id):
    """Queue only a message draft. Candidate review and existing drafts are preserved."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT status, reply_status FROM applications WHERE id=?", (application_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Application not found")
        if row["status"] == "sent":
            raise HTTPException(409, "The reply was already sent")
        if row["reply_status"] in ("pending", "running"):
            raise HTTPException(409, "A reply is already queued or being generated")
        db.execute("UPDATE applications SET reply_status='pending', reply_attempts=0, reply_error=NULL WHERE id=?", (application_id,))
    return {"status": "pending", "task": "reply"}


def queue_review(application_id):
    """Queue only a candidate review; never modify messages or reply state."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT review_status FROM applications WHERE id=?", (application_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Application not found")
        if row["review_status"] in ("pending", "running"):
            raise HTTPException(409, "A candidate review is already queued or running")
        db.execute("UPDATE applications SET review_status='pending', ai_attempts=0, last_error=NULL, next_ai_attempt_at=NULL WHERE id=?", (application_id,))
    return {"status": "pending", "task": "review"}


def queue_insights(application_id):
    """Queue only the CV insights; the review, score and reply are never touched.

    A failed run keeps the previous result, so retrying can never make the panel emptier."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT insights_status FROM applications WHERE id=?", (application_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Application not found")
        if row["insights_status"] in ("pending", "running"):
            raise HTTPException(409, "CV insights are already queued or being extracted")
        db.execute("UPDATE applications SET insights_status='pending', insights_attempts=0, insights_error=NULL WHERE id=?", (application_id,))
    return {"status": "pending", "task": "insights"}


def set_opt_out(application_id, opted_out):
    with connect() as db:
        row = db.execute("SELECT applicant_id FROM applications WHERE id=?", (application_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Application not found")
        db.execute("UPDATE applicants SET opted_out=? WHERE id=?", (1 if opted_out else 0, row["applicant_id"]))
    return {"opted_out": opted_out}


def get_resume(application_id):
    with connect() as db:
        row = db.execute("SELECT cv_name, cv_file FROM applications WHERE id=?", (application_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Application not found")
    return row["cv_name"], bytes(row["cv_file"])
