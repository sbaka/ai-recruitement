import asyncio
import json
import logging
import os
import time
import traceback
import uuid

from backend.repositories.DAL import connect
from backend.services.ai import review_candidate, draft_reply, extract_insights
from backend.services.ai_errors import error_code
from backend.services.settings import is_on
from backend.services.workflows import run_workflows

logger = logging.getLogger(__name__)
WORKER_SECONDS = 3
# Each task owns its status, attempt counter and error column, so one failing never touches another.
# Order matters only for what the person sees first: the assessment, then the reply, then the extras.
TASKS = {
    "review": ("ai_attempts", "last_error"),
    "reply": ("reply_attempts", "reply_error"),
    "insights": ("insights_attempts", "insights_error"),
}


def process_pending():
    """Run independently queued reviews, replies and CV insights once; never retry failures."""
    with connect() as db:
        if not is_on(db, "ai_enabled"):
            return 0
        pending = [dict(row) for row in db.execute("""SELECT a.id, a.message, a.cv_text, a.review_status, a.reply_status, a.insights_status,
            p.first_name, j.title AS job_title, j.requirements FROM applications a
            JOIN applicants p ON p.id=a.applicant_id JOIN job_postings j ON j.id=a.job_posting_id
            WHERE (a.review_status='pending' AND a.ai_attempts=0 AND a.last_error IS NULL)
               OR (a.reply_status='pending' AND a.reply_attempts=0 AND a.reply_error IS NULL)
               OR (a.insights_status='pending' AND a.insights_attempts=0 AND a.insights_error IS NULL)
            ORDER BY a.created_at LIMIT 10""")]
        # Blank notes are skipped so the AI never sees an empty heading.
        knowledge = "\n\n".join("## " + row["label"] + "\n" + row["content_md"].strip()
            for row in db.execute("SELECT label, content_md FROM company_knowledge ORDER BY id")
            if row["content_md"].strip())
    completed = 0
    for item in pending:
        for task, (attempts, error) in TASKS.items():
            if item[task + "_status"] != "pending":
                continue
            with connect() as db:
                if not is_on(db, "ai_enabled"):
                    return completed
                claimed = db.execute("UPDATE applications SET " + task + "_status='running', " + attempts + "=" + attempts + "+1 WHERE id=? AND " + task + "_status='pending' AND " + attempts + "=0 AND " + error + " IS NULL", (item["id"],)).rowcount
                if not claimed:
                    continue
            try:
                if task == "review":
                    result = review_candidate(item, knowledge)
                elif task == "reply":
                    result = draft_reply(item, knowledge)
                else:
                    result = extract_insights(item)
                with connect() as db:
                    if task == "review":
                        db.execute("""UPDATE applications SET review_status='completed', ai_summary=?, ai_category=?, match_score=?,
                            match_evidence=?, message_review_status=?, message_review_reason=?, message_review_score=?, last_error=NULL, next_ai_attempt_at=NULL,
                            status=CASE WHEN status IN ('saved','failed') THEN 'reviewed' ELSE status END WHERE id=?""", (
                            result["summary"], result["category"], result["match_score"], result["match_evidence"],
                            result.get("message_review", {}).get("status", "not_assessed"), result.get("message_review", {}).get("reason", ""),
                            result.get("message_review", {}).get("score"), item["id"]))
                    elif task == "insights":
                        # Only the insights columns change: a failed run keeps the previous result.
                        db.execute("UPDATE applications SET insights_status='completed', cv_insights=?, insights_error=NULL WHERE id=?",
                                   (json.dumps(result), item["id"]))
                    else:
                        # Replace only an unsent draft, after the new draft succeeds.
                        db.execute("DELETE FROM messages WHERE application_id=? AND type='reply' AND status!='sent'", (item["id"],))
                        db.execute("""INSERT INTO messages(id, application_id, direction, type, subject, body, status, generated_by_ai, created_at)
                            VALUES (?,?,?,?,?,?,?,?,?)""", (str(uuid.uuid4()), item["id"], "out", "reply", "Your application for " + item["job_title"], result["reply"], "draft", 1, time.time()))
                        db.execute("UPDATE applications SET reply_status='completed', reply_error=NULL, status='drafted' WHERE id=?", (item["id"],))
                if task == "review":
                    run_workflows(item["id"], "review_completed")
                completed += 1
            except Exception as exc:
                code = error_code(exc)
                with connect() as db:
                    if task == "review":
                        db.execute("""UPDATE applications SET review_status='failed', last_error=?, next_ai_attempt_at=NULL,
                            status=CASE WHEN status='saved' THEN 'failed' ELSE status END WHERE id=?""", (code, item["id"]))
                    elif task == "insights":
                        db.execute("UPDATE applications SET insights_status='failed', insights_error=? WHERE id=?", (code, item["id"]))
                    else:
                        db.execute("UPDATE applications SET reply_status='failed', reply_error=? WHERE id=?", (code, item["id"]))
                # Class and rejecting line only. Never the message or response content.
                origin = traceback.extract_tb(exc.__traceback__)[-1]
                logger.warning("AI %s failed (%s: %s at %s:%s); manual retry required", task, code, type(exc).__name__,
                               os.path.basename(origin.filename), origin.lineno)
    return completed


async def ai_worker():
    while True:
        try:
            await asyncio.to_thread(process_pending)
        except Exception:
            logger.error("AI worker failed; claimed attempts will not be retried")
        await asyncio.sleep(WORKER_SECONDS)
