from fastapi import APIRouter, Depends

from backend.dependencies.auth import require_key
from backend.models.actions import SettingsIn
from backend.services.settings import get_settings, update_settings

router = APIRouter(prefix="/api/settings", dependencies=[Depends(require_key)])


@router.get("")
def settings():
    return get_settings()


@router.put("")
def change_settings(data: SettingsIn):
    return update_settings(data)
