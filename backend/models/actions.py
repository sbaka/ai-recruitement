from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=5000)


class OptOutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opted_out: bool


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ai_enabled: Optional[bool] = None
    automation_paused: Optional[bool] = None

    show_demo_data: Optional[bool] = None
