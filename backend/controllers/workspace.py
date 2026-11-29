from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend.dependencies.auth import require_key
from backend.models.workflows import JobStatusIn
import time
from backend.repositories.DAL import connect
from backend.repositories.consts import ABOUT_LABEL, LEGACY_ABOUT_LABEL, PROCESS_LABEL, VALUES_LABEL
from backend.services.ai import mock_reply, mock_review

router = APIRouter(prefix="/api/workspace",
                   dependencies=[Depends(require_key)])


class KnowledgeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    about: str = Field(max_length=10000)
    values: str = Field(max_length=10000)
    hiring_process: str = Field(max_length=10000)


class SimulationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role_id: str = Field(max_length=100)
    first_name: str = Field(min_length=1, max_length=80)
    cv_text: str = Field(min_length=1, max_length=6000)


@router.get("")
def workspace():
    with connect() as db:
        jobs = [dict(row) for row in db.execute(
            "SELECT id, title, description, requirements, tags, status, closed_by_workflow_id, closed_at FROM job_postings ORDER BY created_at, id")]
        notes = {row["label"]: row["content_md"] for row in db.execute(
            "SELECT label, content_md FROM company_knowledge ORDER BY id")}
    return {"jobs": jobs, "knowledge": {"about": notes.get(ABOUT_LABEL, ""), "values": notes.get(VALUES_LABEL, ""), "hiring_process": notes.get(PROCESS_LABEL, "")}}


@router.put("/knowledge")
def save_knowledge(data: KnowledgeIn):
    with connect() as db:
        for label, content in [(ABOUT_LABEL, data.about), (VALUES_LABEL, data.values), (PROCESS_LABEL, data.hiring_process)]:
            db.execute("DELETE FROM company_knowledge WHERE label=?", (label,))
            db.execute(
                "INSERT INTO company_knowledge(label, content_md) VALUES (?,?)", (label, content))
        db.execute("DELETE FROM company_knowledge WHERE label=?", (LEGACY_ABOUT_LABEL,))
    return workspace()


@router.post("/simulate")
def simulate(data: SimulationIn):
    with connect() as db:
        job = db.execute(
            "SELECT title, requirements FROM job_postings WHERE id=?", (data.role_id,)).fetchone()
    if not job:
        raise HTTPException(422, "Choose an existing job posting")
    item = {"first_name": data.first_name,
                        "job_title": job["title"], "requirements": job["requirements"], "cv_text": data.cv_text}
    result = {**mock_review(item), **mock_reply(item)}
    return {**result, "mode": "mock", "persisted": False}


@router.put('/jobs/{job_id}/status')
def set_job_status(job_id: str, data: JobStatusIn):
    with connect() as db:
        if not db.execute('SELECT 1 FROM job_postings WHERE id=?', (job_id,)).fetchone():
            raise HTTPException(404, 'Job posting not found')
        if data.status == 'open':
            db.execute("UPDATE job_postings SET status='open',closed_by_workflow_id=NULL,closed_at=NULL WHERE id=?", (job_id,))
        else:
            db.execute("UPDATE job_postings SET status='closed',closed_at=? WHERE id=? AND status='open'", (time.time(),job_id))
    return workspace()
