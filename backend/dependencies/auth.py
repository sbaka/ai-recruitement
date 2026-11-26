import hmac
import os
from typing import Optional

from fastapi import HTTPException, Header


def require_key(authorization: Optional[str] = Header(default=None)):
    key = os.environ.get("WORDPRESS_API_KEY", "")
    if len(key) < 32:
        raise HTTPException(503, "Application intake is not configured")
    if not authorization or not hmac.compare_digest(authorization, "Bearer " + key):
        raise HTTPException(401, "Invalid integration credentials")
