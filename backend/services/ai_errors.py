import json

import httpx


class AIResponseError(Exception):
    """The provider returned an unusable response, without retaining its contents."""


class AITruncatedResponse(AIResponseError):
    """The provider reached its output limit before finishing the draft."""


class AIProviderError(Exception):
    def __init__(self, status_code):
        self.status_code = status_code
        super().__init__("AI provider request failed")


def error_code(exc):
    if isinstance(exc, AITruncatedResponse):
        return "ai_truncated_response"
    if isinstance(exc, AIProviderError):
        if exc.status_code in (401, 403):
            return "ai_auth"
        if exc.status_code == 429:
            return "ai_rate_limit"
        if exc.status_code in (400, 404, 422):
            return "ai_configuration"
        return "ai_unavailable"
    if isinstance(exc, httpx.TimeoutException):
        return "ai_timeout"
    if isinstance(exc, httpx.RequestError):
        return "ai_connection"
    if isinstance(exc, (AIResponseError, json.JSONDecodeError, KeyError, TypeError, ValueError)):
        return "ai_invalid_response"
    if type(exc).__name__ == "AIConfigError":
        return "ai_configuration"
    return "ai_unknown"


ERRORS = {
    "ai_interrupted": ("AI processing was interrupted", "The previous attempt did not finish. Retry manually when ready.", False),
    "ai_truncated_response": ("AI response was cut short", "The provider reached its output limit. Retry manually when ready.", False),
    "ai_auth": ("AI access was denied", "Ask your administrator to check the AI provider credentials and permissions.", False),
    "ai_configuration": ("AI setup needs attention", "Ask your administrator to check the AI credentials, endpoint and model, then retry.", False),
    "ai_rate_limit": ("AI request limit reached", "The provider is receiving too many requests. Wait before retrying manually.", False),
    "ai_timeout": ("AI took too long to respond", "The request timed out. Retry manually when ready.", False),
    "ai_connection": ("Cannot connect to the AI service", "Check the AI service connection. Retry manually when ready.", False),
    "ai_unavailable": ("AI service is unavailable", "The provider could not complete the request. Retry manually when ready.", False),
    "ai_invalid_response": ("AI returned unreadable output", "The response could not be used safely. We will request a new draft.", False),
    "ai_unknown": ("AI processing could not finish", "The request could not be completed. Try again or contact your administrator if this continues.", False),
}
LEGACY_CODES = {"JSONDecodeError": "ai_invalid_response", "KeyError": "ai_invalid_response", "ValueError": "ai_invalid_response", "TypeError": "ai_invalid_response", "AIConfigError": "ai_configuration", "HTTPStatusError": "ai_unavailable", "ConnectError": "ai_connection", "ReadTimeout": "ai_timeout", "TimeoutException": "ai_timeout"}


def describe_error(code, status, attempts, retry_at=None):
    if not code:
        return None
    code = LEGACY_CODES.get(code, code)
    if code not in ERRORS:
        code = "ai_unknown"
    title, message, _ = ERRORS[code]
    return {"code": code, "title": title, "message": message + " Automatic retries are off.", "retrying": False,
            "attempts": attempts, "retry_at": None}
