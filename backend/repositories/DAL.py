import os
from pathlib import Path
import sqlite3
from contextlib import contextmanager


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


@contextmanager
def connect():
    path = Path(os.environ.get("DATABASE_PATH", str(
        Path(__file__).parent / "data" / "applications.sqlite3")))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()
