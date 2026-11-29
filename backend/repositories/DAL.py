import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from backend.repositories.consts import COMPANY_DESCRIPTION, DEFAULT_SETTINGS, JOBS, KNOWLEDGE


def database_path():
    # Default lives in backend/data (this file is backend/repositories/DAL.py).
    default = Path(__file__).parent.parent / "data" / "demo.sqlite3"
    return Path(os.environ.get("DATABASE_PATH", str(default)))


def initialize():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS job_postings (
            id TEXT PRIMARY KEY, title TEXT NOT NULL,
            company_description TEXT NOT NULL DEFAULT '', description TEXT NOT NULL,
            requirements TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open', created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS applicants (
            id TEXT PRIMARY KEY, first_name TEXT NOT NULL, last_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE, phone TEXT NOT NULL DEFAULT '',
            opted_out INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS applications (
            id TEXT PRIMARY KEY,
            applicant_id TEXT NOT NULL REFERENCES applicants(id),
            job_posting_id TEXT NOT NULL REFERENCES job_postings(id),
            status TEXT NOT NULL DEFAULT 'saved',
            cv_name TEXT NOT NULL, cv_file BLOB NOT NULL, cv_text TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL DEFAULT '', portfolio TEXT,
            consent_at REAL NOT NULL, source TEXT NOT NULL,
            ai_summary TEXT, ai_category TEXT, match_score INTEGER, match_evidence TEXT,
            ai_attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT,
            created_at REAL NOT NULL,
            UNIQUE(applicant_id, job_posting_id)
        );
        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            application_id TEXT NOT NULL REFERENCES applications(id),
            direction TEXT NOT NULL, type TEXT NOT NULL,
            subject TEXT NOT NULL DEFAULT '', body TEXT NOT NULL,
            status TEXT NOT NULL, generated_by_ai INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL, sent_at REAL
        );
        CREATE TABLE IF NOT EXISTS company_knowledge (
            id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL, content_md TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        db.executescript("""
        CREATE TABLE IF NOT EXISTS workflows (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
            job_posting_id TEXT REFERENCES job_postings(id), trigger TEXT NOT NULL,
            definition TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL,
            deleted_at REAL
        );
        CREATE TABLE IF NOT EXISTS workflow_runs (
            id TEXT PRIMARY KEY, workflow_id TEXT NOT NULL REFERENCES workflows(id),
            application_id TEXT NOT NULL REFERENCES applications(id), trigger TEXT NOT NULL,
            status TEXT NOT NULL, log TEXT NOT NULL DEFAULT '[]',
            snapshot TEXT NOT NULL, started_at REAL NOT NULL, finished_at REAL,
            UNIQUE(workflow_id, application_id, trigger)
        );
        CREATE INDEX IF NOT EXISTS workflow_runs_recent ON workflow_runs(started_at DESC);
        """)
        db.execute("UPDATE workflow_runs SET status='failed', finished_at=?, log=json_insert(log, '$[#]', json_object('status','failed','result','Interrupted; no automatic retry')) WHERE status='running'", (time.time(),))
        for table, additions in [
            ('applications', [('hr_flag_reason', 'TEXT')]),
            ('job_postings', [('closed_by_workflow_id', 'TEXT'), ('closed_at', 'REAL')]),
        ]:
            existing = {row['name'] for row in db.execute('PRAGMA table_info(' + table + ')')}
            for name, definition in additions:
                if name not in existing:
                    db.execute('ALTER TABLE ' + table + ' ADD COLUMN ' + name + ' ' + definition)
        db.execute("UPDATE messages SET status='failed' WHERE type='workflow' AND status='sending'")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(applications)")}
        if "next_ai_attempt_at" not in columns:
            db.execute("ALTER TABLE applications ADD COLUMN next_ai_attempt_at REAL")
        if "message_review_status" not in columns:
            db.execute("ALTER TABLE applications ADD COLUMN message_review_status TEXT NOT NULL DEFAULT 'not_assessed'")
        if "message_review_reason" not in columns:
            db.execute("ALTER TABLE applications ADD COLUMN message_review_reason TEXT NOT NULL DEFAULT ''")
        if "message_review_score" not in columns:
            db.execute("ALTER TABLE applications ADD COLUMN message_review_score INTEGER CHECK(message_review_score BETWEEN 0 AND 100)")
        if "cv_insights" not in columns:
            db.execute("ALTER TABLE applications ADD COLUMN cv_insights TEXT")
        # CV insights are their own queued job, so they own their status, attempts and error.
        # Existing rows default to 'idle' (not queued); a stored result counts as completed.
        if "insights_status" not in columns:
            db.execute("ALTER TABLE applications ADD COLUMN insights_status TEXT NOT NULL DEFAULT 'idle'")
            db.execute("UPDATE applications SET insights_status='completed' WHERE cv_insights IS NOT NULL")
        for name, definition in [("insights_attempts", "INTEGER NOT NULL DEFAULT 0"), ("insights_error", "TEXT")]:
            if name not in columns:
                db.execute("ALTER TABLE applications ADD COLUMN " + name + " " + definition)
        if "review_status" not in columns:
            db.execute("ALTER TABLE applications ADD COLUMN review_status TEXT NOT NULL DEFAULT 'pending'")
            db.execute("UPDATE applications SET review_status='completed' WHERE ai_summary IS NOT NULL AND status IN ('drafted','approved','sent')")
            db.execute("UPDATE applications SET review_status='failed' WHERE status='failed'")
        for name, definition in [("reply_status", "TEXT NOT NULL DEFAULT 'idle'"), ("reply_attempts", "INTEGER NOT NULL DEFAULT 0"), ("reply_error", "TEXT")]:
            if name not in columns:
                db.execute("ALTER TABLE applications ADD COLUMN " + name + " " + definition)
        db.execute("UPDATE applications SET reply_status='completed' WHERE reply_status='idle' AND EXISTS (SELECT 1 FROM messages WHERE application_id=applications.id AND type='reply' AND status IN ('draft','held','failed'))")
        db.execute("UPDATE applications SET review_status='failed', last_error=COALESCE(last_error, 'ai_interrupted') WHERE review_status='running'")
        db.execute("UPDATE applications SET reply_status='failed', reply_error='ai_interrupted' WHERE reply_status='running'")
        db.execute("UPDATE applications SET insights_status='failed', insights_error=COALESCE(insights_error, 'ai_interrupted') WHERE insights_status='running'")
        db.execute("UPDATE applications SET insights_status='failed' WHERE insights_status='pending' AND (insights_attempts>0 OR insights_error IS NOT NULL)")
        # Legacy queued retries must never restart when the service is reloaded.
        db.execute("""UPDATE applications SET status='failed', next_ai_attempt_at=NULL, last_error=COALESCE(last_error, 'ai_interrupted')
            WHERE status='saved' AND (ai_attempts>0 OR last_error IS NOT NULL)""")
        db.execute("UPDATE applications SET next_ai_attempt_at=NULL WHERE next_ai_attempt_at IS NOT NULL")
        db.execute("UPDATE applications SET review_status='failed' WHERE review_status='pending' AND (ai_attempts>0 OR last_error IS NOT NULL)")
        for job in JOBS:
            db.execute(
                "INSERT OR IGNORE INTO job_postings(id, title, company_description, description, requirements, tags, created_at) VALUES (?,?,?,?,?,?,?)",
                (job["id"], job["title"], COMPANY_DESCRIPTION, job["description"], job["requirements"], job["tags"], time.time()))
        for key, value in DEFAULT_SETTINGS.items():
            db.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?,?)", (key, value))
        if not db.execute("SELECT 1 FROM company_knowledge").fetchone():
            db.executemany("INSERT INTO company_knowledge(label, content_md) VALUES (?,?)", KNOWLEDGE)


@contextmanager
def connect():
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()
