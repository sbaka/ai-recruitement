"""Validation and source checks for optional structured review insights."""
import math
import re
import unicodedata

from backend.services.ai_errors import AIResponseError

CONFIDENCE = {"high", "medium", "low", "not_assessed"}

# Models quote a CV's en dash and curly apostrophe back as "-" and "'".
# Typographic punctuation is not content, so compare on a canonical form.
# Words, digits and letters are untouched, so invented text still fails the check.
# Code points, not literals: these characters look alike (or are invisible) in an editor.
_HYPHEN_LIKE = (0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212)  # hyphens, en/em dashes, minus
_APOSTROPHE_LIKE = (0x2018, 0x2019, 0x201A, 0x201B, 0x2032)  # curly single quotes, prime
_QUOTE_LIKE = (0x201C, 0x201D, 0x201E, 0x201F, 0x2033)  # curly double quotes
_SOFT_HYPHEN = 0x00AD  # invisible, inserted by line wrapping
_PUNCTUATION = {
    **{c: "-" for c in _HYPHEN_LIKE},
    **{c: "'" for c in _APOSTROPHE_LIKE},
    **{c: '"' for c in _QUOTE_LIKE},
    _SOFT_HYPHEN: None,
}


def normalize(text):
    """Canonical form for verbatim-excerpt checks: NFKC, plain punctuation, one space, no case."""
    text = unicodedata.normalize("NFKC", text).translate(_PUNCTUATION)
    return re.sub(r"\s+", " ", text).strip().casefold()


def parse_insights(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise AIResponseError("AI returned invalid CV insights")
    try:
        experience = value["experience"]
        activity = value["latest_activity"]
        sentiment = value["sentiment"]
        projects = value["projects"]
        gaps = value["gaps"]
        for item in (experience, activity, sentiment):
            if not isinstance(item, dict) or item["confidence"] not in CONFIDENCE:
                raise ValueError()
            if not isinstance(item["evidence"], str) or len(item["evidence"]) > 800:
                raise ValueError()
        years = experience["years"]
        if years is not None and (isinstance(years, bool) or not isinstance(years, (int, float)) or not math.isfinite(years) or not 0 <= years <= 100):
            raise ValueError()
        label = activity["label"]
        if label is not None and (not isinstance(label, str) or not label.strip() or len(label) > 180):
            raise ValueError()
        if (years is not None and not experience["evidence"].strip()) or (label is not None and not activity["evidence"].strip()):
            raise ValueError()
        if sentiment["label"] not in ("positive", "neutral", "negative", "mixed", "not_assessed"):
            raise ValueError()
        if sentiment["label"] != "not_assessed" and not sentiment["evidence"].strip():
            raise ValueError()
        if not isinstance(projects, list) or len(projects) > 6 or not isinstance(gaps, list) or len(gaps) > 6:
            raise ValueError()
        for project in projects:
            if not isinstance(project, dict):
                raise ValueError()
            for key in ("name", "description", "evidence"):
                if not isinstance(project[key], str) or not project[key].strip() or len(project[key]) > 800:
                    raise ValueError()
        for gap in gaps:
            if not isinstance(gap, dict) or gap["kind"] not in ("timeline", "requirement", "information"):
                raise ValueError()
            for key in ("title", "question"):
                if not isinstance(gap[key], str) or not gap[key].strip() or len(gap[key]) > 800:
                    raise ValueError()
            # A gap is something the CV lacks, so there may be nothing to quote.
            if not isinstance(gap["evidence"], str) or len(gap["evidence"]) > 800:
                raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise AIResponseError("AI returned invalid CV insights") from None
    return {
        "experience": {"years": years, "evidence": experience["evidence"], "confidence": experience["confidence"]},
        "latest_activity": {"label": label, "evidence": activity["evidence"], "confidence": activity["confidence"]},
        "projects": [{key: project[key] for key in ("name", "description", "evidence")} for project in projects],
        "sentiment": {key: sentiment[key] for key in ("label", "confidence", "evidence")},
        "gaps": [{key: gap[key] for key in ("kind", "title", "evidence", "question")} for gap in gaps],
    }


def ground_insights(insights, cv_text, message):
    """Every extracted fact needs a real source excerpt; gaps remain review questions."""
    if insights is None:
        return
    cv = normalize(cv_text)
    for fact in (insights["experience"], insights["latest_activity"], *insights["projects"]):
        evidence = normalize(fact["evidence"])
        if evidence and evidence not in cv:
            raise AIResponseError(
                "CV insight evidence was not found in the submitted CV")
    sentiment = insights["sentiment"]
    if not message.strip():
        insights["sentiment"] = {"label": "not_assessed",
                                 "confidence": "not_assessed", "evidence": ""}
    elif sentiment["label"] != "not_assessed" and normalize(sentiment["evidence"]) not in normalize(message):
        raise AIResponseError(
            "Sentiment evidence was not found in the application message")
