"""Strict, bounded workflow definitions shared by create and update."""
import math
from string import Formatter
from typing import Literal, Optional
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


def validate_url(value):
    try:
        url = urlsplit(value)
        valid = url.scheme in ('http', 'https') and url.hostname and not url.username and not url.password and not url.fragment
        url.port
    except ValueError:
        valid = False
    if not valid or any(c.isspace() for c in value):
        raise ValueError('Use an HTTP or HTTPS URL without credentials or fragments')


def validate_definition(value):
    def keys(obj, allowed, required):
        if not isinstance(obj, dict) or set(obj) - set(allowed) or set(required) - set(obj):
            raise ValueError('Unknown or missing workflow fields')

    def text(value, limit, template=False):
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError('Workflow text is empty or too long')
        if template:
            for _, name, spec, conversion in Formatter().parse(value):
                if name is not None and (name not in {'first_name', 'last_name', 'job_title', 'meeting_link'} or spec or conversion):
                    raise ValueError('Unsupported template placeholder')

    total = 0
    def steps(items, depth=0):
        nonlocal total
        if not isinstance(items, list) or depth > 5:
            raise ValueError('Workflow nesting exceeds 5 levels')
        for step in items:
            total += 1
            if total > 100:
                raise ValueError('Workflow exceeds 100 steps')
            if not isinstance(step, dict):
                raise ValueError('Invalid step')
            if step.get('type') == 'condition':
                keys(step, ['type', 'if', 'then', 'else'], ['type', 'if', 'then'])
                group = step['if']
                keys(group, ['mode', 'comparisons'], ['mode', 'comparisons'])
                if group['mode'] not in ('all', 'any') or not isinstance(group['comparisons'], list) or not 1 <= len(group['comparisons']) <= 20:
                    raise ValueError('Choose all/any and 1 to 20 comparisons')
                for rule in group['comparisons']:
                    keys(rule, ['field', 'operator', 'value', 'threshold'], ['field', 'operator', 'value'])
                    field = rule['field']
                    if field not in ('score', 'cv_score', 'message_score', 'message_flagged', 'source', 'qualified_count') or rule['operator'] not in ('>=', '>', '<=', '<', '=', '!='):
                        raise ValueError('Unknown comparison field or operator')
                    v = rule['value']
                    if field in ('source', 'message_flagged'):
                        if rule['operator'] not in ('=', '!=') or (field == 'source' and (not isinstance(v, str) or len(v) > 100)) or (field == 'message_flagged' and type(v) is not bool):
                            raise ValueError('Invalid text or boolean comparison')
                    elif type(v) not in (int, float) or not math.isfinite(v) or v < 0 or (field != 'qualified_count' and v > 100) or (field == 'qualified_count' and (type(v) is not int or v > 1000000)):
                        raise ValueError('Invalid numeric comparison')
                    if field == 'qualified_count':
                        threshold = rule.get('threshold', 70)
                        if type(threshold) is not int or not 0 <= threshold <= 100:
                            raise ValueError('Qualification threshold must be 0 to 100')
                    elif 'threshold' in rule:
                        raise ValueError('Threshold is only available for qualified counts')
                steps(step['then'], depth + 1)
                steps(step.get('else', []), depth + 1)
            elif step.get('type') == 'action':
                action = step.get('action')
                required = ['type', 'action']
                if action == 'send_email':
                    keys(step, required + ['subject', 'body', 'mode', 'meeting_link'], required + ['subject', 'body'])
                    text(step['subject'], 200, True)
                    if '\n' in step['subject'] or '\r' in step['subject']:
                        raise ValueError('Email subject must be one line')
                    text(step['body'], 5000, True)
                    if step.get('mode', 'draft') not in ('draft', 'auto'):
                        raise ValueError('Invalid email mode')
                    if 'meeting_link' in step and (not isinstance(step['meeting_link'], str) or len(step['meeting_link']) > 2000):
                        raise ValueError('Invalid meeting link')
                    if step.get('meeting_link'):
                        text(step['meeting_link'], 2000)
                        validate_url(step['meeting_link'])
                elif action == 'flag_for_review':
                    keys(step, required + ['reason'], required + ['reason'])
                    text(step['reason'], 1000)
                elif action == 'call_webhook':
                    keys(step, required + ['url', 'secret'], required + ['url'])
                    text(step['url'], 2000)
                    validate_url(step['url'])
                    if 'secret' in step and (not isinstance(step['secret'], str) or len(step['secret']) > 1000):
                        raise ValueError('Invalid webhook secret')
                elif action == 'close_posting':
                    keys(step, required, required)
                else:
                    raise ValueError('Unknown action')
            else:
                raise ValueError('Unknown step type')
    keys(value, ['steps'], ['steps'])
    steps(value['steps'])
    if not total:
        raise ValueError('Add at least one step')
    return value


class WorkflowIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=120)
    enabled: bool = False
    job_posting_id: Optional[str] = Field(default=None, min_length=1, max_length=100)
    trigger: Literal['review_completed', 'application_received']
    definition: dict

    @field_validator('name')
    @classmethod
    def name_not_blank(cls, value):
        if not value.strip():
            raise ValueError('Name cannot be blank')
        return value.strip()

    @field_validator('definition')
    @classmethod
    def definition_valid(cls, value):
        return validate_definition(value)


class DryRunIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    application_id: str = Field(min_length=1, max_length=100)


class JobStatusIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: Literal['open', 'closed']
