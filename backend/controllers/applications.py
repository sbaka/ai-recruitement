from fastapi import Depends, APIRouter, Response

from backend.models.application import Application
from backend.services.applications import create_application, get_applications
from backend.dependencies.auth import require_key


router = APIRouter()


@router.post("/api/applications", dependencies=[Depends(require_key)])
def submit_application(data: Application, response: Response):
    result = create_application(data)
    response.status_code = 201 if result["status"] == "created" else 200
    return result


@router.get("/api/applications", dependencies=[Depends(require_key)])
def applications(respons):
    result = get_applications()
    return result
