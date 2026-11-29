"""Transparent application scoring shared by the list and candidate detail."""

CV_WEIGHT = 70
MESSAGE_WEIGHT = 30


def message_assessment(message, status, score):
    """Resolve presence from the submitted text, never from an AI presence claim."""
    if not (message or "").strip():
        return "not_provided", None
    if status == "not_provided":
        # Legacy model output can contradict the actual submitted message.
        return "needs_review", None
    if status not in ("relevant", "needs_review"):
        return "not_assessed", None
    if score is not None and score < 50:
        return "needs_review", score
    return status, score


def application_scoring(item):
    provided = bool((item.get("message") or "").strip())
    status, message_score = message_assessment(
        item.get("message"), item.get("message_review_status"), item.get("message_review_score"))
    cv_score = item.get("match_score")
    cv_weight, message_weight = (CV_WEIGHT, MESSAGE_WEIGHT) if provided else (100, 0)
    score = None
    if cv_score is not None and (not provided or message_score is not None):
        # Round half up consistently, rather than using Python's banker's rounding.
        score = (cv_score * cv_weight + (message_score or 0) * message_weight + 50) // 100
    return {
        "score": score,
        "cv_score": cv_score,
        "message_score": message_score,
        "cv_weight": cv_weight,
        "message_weight": message_weight,
        "message_provided": provided,
        "message_flagged": status == "needs_review",
    }
