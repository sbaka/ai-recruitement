"""WordPress intake, AI-drafted replies and the HR dashboard API."""
import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .controllers.applications import router as applications_router
from .controllers.settings import router as settings_router
from .controllers.workspace import router as workspace_router
from .controllers.workflows import router as workflows_router
from .middleware.body_limits import BodyLimit
from .repositories.DAL import initialize
from .services.worker import ai_worker

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app):
    initialize()
    task = asyncio.create_task(ai_worker())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Recruitment intake", lifespan=lifespan)
app.add_middleware(BodyLimit)
app.include_router(applications_router)
app.include_router(settings_router)
app.include_router(workspace_router)
app.include_router(workflows_router)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Do not echo CV contents or personal details in validation responses.
    return JSONResponse({"detail": [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]}, status_code=422)


@app.get("/")
def health():
    return {"status": "ok"}
