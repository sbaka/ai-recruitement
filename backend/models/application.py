from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, StrictBool, field_validator
from typing import Optional


class Application(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    email: EmailStr = Field(max_length=254)
    role_id: str = Field(min_length=1, max_length=100)
    phone: str = Field(default="", max_length=40)
    portfolio: Optional[HttpUrl] = None
    message: str = Field(default="", max_length=3000)
    consent: StrictBool
    source: str = Field(default="wordpress", min_length=1, max_length=200)
    resume_name: str = Field(min_length=1, max_length=200)
    resume_base64: str = Field(min_length=1, max_length=6990508)

    @field_validator("first_name", "last_name", "phone", "resume_name", "source")
    @classmethod
    def no_control_characters(cls, value):
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("Control characters are not allowed")
        return value

    @field_validator("consent")
    @classmethod
    def consent_required(cls, value):
        if not value:
            raise ValueError("Consent is required")
        return value
