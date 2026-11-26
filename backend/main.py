"""Authenticated WordPress intake and a durable acknowledgment outbox."""
import asyncio
import hmac
import logging
import os

from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from .middleware.body_limits import BodyLimit
from .repositories.DAL import initialize
from .services.emailing import acknowledgment_worker
from .controllers.applications import router


logger = logging.getLogger(__name__)






@asynccontextmanager
async def lifespan(app):
    initialize()
    task = asyncio.create_task(acknowledgment_worker())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task





app = FastAPI(title="Recruitment intake", lifespan=lifespan)




app.add_middleware(BodyLimit)
app.include_router(router)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Do not echo CV contents or personal details in validation responses.
    return JSONResponse({"detail": [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]}, status_code=422)


@app.get("/")
def health():
    return {"status": "ok"}
