from fastapi import APIRouter, Depends, Response
from pathlib import Path
from urllib.parse import quote

from backend.dependencies.auth import require_key
from backend.models.actions import ApproveIn, OptOutIn
from backend.models.application import Application
from backend.services.applications import (
    approve_reply, create_application, get_application, get_applications, get_resume, regenerate, queue_insights, queue_review, set_opt_out)

router = APIRouter(prefix="/api/applications", dependencies=[Depends(require_key)])


@router.post("")
def submit_application(data: Application, response: Response):
    result = create_application(data)
    response.status_code = 201 if result["status"] == "created" else 200
    return result


@router.get("")
def applications():
    return get_applications()


@router.get("/{application_id}")
def application(application_id: str):
    return get_application(application_id)


@router.post("/{application_id}/approve")
def approve(application_id: str, data: ApproveIn):
    return approve_reply(application_id, data.body)


@router.post("/{application_id}/regenerate")
def regenerate_draft(application_id: str):
    return regenerate(application_id)


@router.post("/{application_id}/opt-out")
def opt_out(application_id: str, data: OptOutIn):
    return set_opt_out(application_id, data.opted_out)


@router.get("/{application_id}/resume")
def resume(application_id: str):
    name, content = get_resume(application_id)
    suffix = Path(name).suffix.lower()
    types = {".pdf": "application/pdf", ".doc": "application/msword", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
    disposition = "inline" if suffix == ".pdf" else "attachment"
    return Response(content, media_type=types.get(suffix, "application/octet-stream"), headers={
        "Content-Disposition": disposition + "; filename*=UTF-8''" + quote(name, safe=""),
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
    })


@router.post("/{application_id}/review")
def review_candidate(application_id: str):
    return queue_review(application_id)


@router.post("/{application_id}/insights")
def extract_cv_insights(application_id: str):
    return queue_insights(application_id)


@router.post("/{application_id}/generate-reply")
def generate_reply(application_id: str):
    return regenerate(application_id)
