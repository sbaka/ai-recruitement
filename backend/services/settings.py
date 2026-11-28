from backend.repositories.DAL import connect
from backend.services.ai import mode


def is_on(db, key):
    row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return bool(row) and row["value"] == "true"


def get_settings():
    with connect() as db:
        return {
            "ai_enabled": is_on(db, "ai_enabled"),
            "automation_paused": is_on(db, "automation_paused"),
            "ai_mode": mode(),
        }


def update_settings(data):
    with connect() as db:
        for key, value in data.model_dump(exclude_none=True).items():
            db.execute("UPDATE settings SET value=? WHERE key=?", ("true" if value else "false", key))
    return get_settings()
