import asyncio
import logging
import time
import uuid

from backend.repositories.DAL import connect
from backend.repositories.consts import MAX_AI_ATTEMPTS
from backend.services.ai import draft_reply
from backend.services.settings import is_on

logger = logging.getLogger(__name__)
WORKER_SECONDS = 3


def process_pending():
    """Draft replies for saved applications. Does nothing while the AI switch is off. Returns how many were drafted."""
    with connect() as db:
        if not is_on(db, "ai_enabled"):
            return 0
        pending = [dict(row) for row in db.execute("""SELECT a.id, a.message, a.cv_text, p.first_name,
                j.title AS job_title, j.requirements
            FROM applications a
            JOIN applicants p ON p.id=a.applicant_id
            JOIN job_postings j ON j.id=a.job_posting_id
            WHERE a.status='saved' ORDER BY a.created_at LIMIT 10""")]
        knowledge = "\n\n".join("## " + row["label"] + "\n" + row["content_md"]
                                for row in db.execute("SELECT label, content_md FROM company_knowledge"))
    drafted = 0
    for item in pending:
        with connect() as db:
            if not is_on(db, "ai_enabled"):  # switched off while we were working
                break
        try:
            result = draft_reply(item, knowledge)
        except Exception as exc:
            # The application stays saved and is retried on the next cycle.
            with connect() as db:
                db.execute("""UPDATE applications SET ai_attempts=ai_attempts+1, last_error=?,
                    status=CASE WHEN ai_attempts+1>=? THEN 'failed' ELSE 'saved' END WHERE id=?""",
                           (type(exc).__name__, MAX_AI_ATTEMPTS, item["id"]))
            logger.warning("AI draft failed (%s)", type(exc).__name__)
            continue
        now = time.time()
        with connect() as db:
            db.execute("""UPDATE applications SET status='drafted', ai_summary=?, ai_category=?, match_score=?,
                match_evidence=?, last_error=NULL WHERE id=?""",
                       (result["summary"], result["category"], result["match_score"], result["match_evidence"], item["id"]))
            db.execute("""INSERT INTO messages(id, application_id, direction, type, subject, body, status, generated_by_ai, created_at)
                VALUES (?,?,?,?,?,?,?,?,?)""", (str(uuid.uuid4()), item["id"], "out", "reply",
                                                "Your application for " + item["job_title"], result["reply"], "draft", 1, now))
        drafted += 1
    return drafted


async def ai_worker():
    while True:
        try:
            await asyncio.to_thread(process_pending)
        except Exception:
            logger.error("AI worker failed; retrying next cycle")
        await asyncio.sleep(WORKER_SECONDS)
