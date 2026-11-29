"""One-attempt workflow execution. A committed claim precedes every side effect."""
import hashlib
import hmac
import json
import logging
import operator
import sqlite3
import time
import uuid

import httpx
from fastapi import HTTPException

from backend.repositories.DAL import connect
from backend.services.scoring import application_scoring
from backend.services.settings import is_on
from backend.services.emailing import send_email

logger = logging.getLogger(__name__)
OPS = {'>=': operator.ge, '>': operator.gt, '<=': operator.le, '<': operator.lt, '=': operator.eq, '!=': operator.ne}


def context(application_id, trigger):
    with connect() as db:
        row = db.execute("""SELECT a.*, p.first_name, p.last_name, p.email, p.opted_out,
            j.title AS job_title FROM applications a JOIN applicants p ON p.id=a.applicant_id
            JOIN job_postings j ON j.id=a.job_posting_id WHERE a.id=?""", (application_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Application not found')
        item = dict(row)
        peers = [dict(r) for r in db.execute('SELECT id, match_score, message, message_review_status, message_review_score, review_status FROM applications WHERE job_posting_id=?', (item['job_posting_id'],))]
    item.pop('cv_file', None)
    scores = application_scoring(item)
    if trigger == 'application_received':
        scores = {k: None for k in scores}
    return item, scores, peers


def encode(row):
    result = dict(row)
    for key in ('definition', 'log', 'snapshot'):
        if key in result:
            result[key] = json.loads(result[key])
    if 'enabled' in result:
        result['enabled'] = bool(result['enabled'])
    return result


def workflow(workflow_id):
    with connect() as db:
        row = db.execute('SELECT * FROM workflows WHERE id=? AND deleted_at IS NULL', (workflow_id,)).fetchone()
    if not row:
        raise HTTPException(404, 'Workflow not found')
    return encode(row)


def save_workflow(data, workflow_id=None):
    if workflow_id:
        workflow(workflow_id)
    now = time.time()
    workflow_id = workflow_id or str(uuid.uuid4())
    with connect() as db:
        if data.job_posting_id and not db.execute('SELECT 1 FROM job_postings WHERE id=?', (data.job_posting_id,)).fetchone():
            raise HTTPException(422, 'Choose an existing job posting')
        db.execute("""INSERT INTO workflows(id,name,enabled,job_posting_id,trigger,definition,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,enabled=excluded.enabled,
            job_posting_id=excluded.job_posting_id,trigger=excluded.trigger,definition=excluded.definition,updated_at=excluded.updated_at""",
            (workflow_id, data.name, data.enabled, data.job_posting_id, data.trigger, json.dumps(data.definition), now, now))
    return workflow(workflow_id)


def list_workflows():
    with connect() as db:
        return {'workflows': [encode(r) for r in db.execute("""SELECT w.*,
            (SELECT COUNT(*) FROM workflow_runs r WHERE r.workflow_id=w.id) AS run_count,
            (SELECT MAX(started_at) FROM workflow_runs r WHERE r.workflow_id=w.id) AS last_run
            FROM workflows w WHERE deleted_at IS NULL ORDER BY created_at DESC""")]}


def runs(workflow_id=None):
    with connect() as db:
        return {'runs': [encode(r) for r in db.execute("""SELECT r.*, w.name AS workflow_name,
            p.first_name || ' ' || p.last_name AS applicant_name FROM workflow_runs r
            JOIN workflows w ON w.id=r.workflow_id JOIN applications a ON a.id=r.application_id
            JOIN applicants p ON p.id=a.applicant_id WHERE (? IS NULL OR r.workflow_id=?)
            ORDER BY r.started_at DESC LIMIT 100""", (workflow_id, workflow_id))]}


def send_message(message_id, body=None):
    """Approve an individual workflow draft, checking sending rules at the last moment."""
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""SELECT m.*, p.email, p.opted_out FROM messages m
            JOIN applications a ON a.id=m.application_id JOIN applicants p ON p.id=a.applicant_id
            WHERE m.id=? AND m.type='workflow'""", (message_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Workflow message not found')
        if row['status'] not in ('draft', 'held', 'failed'):
            raise HTTPException(409, 'This message is already sent or being sent')
        body = row['body'] if body is None else body
        reason = 'Applicant opted out of messages' if row['opted_out'] else 'Sending is paused' if is_on(db, 'automation_paused') else None
        if reason:
            db.execute("UPDATE messages SET body=?,status='held' WHERE id=?", (body, message_id))
            return {'status': 'held', 'reason': reason}
        # Commit the claim before SMTP; an interrupted send must never be sent again automatically.
        db.execute("UPDATE messages SET body=?,status='sending' WHERE id=?", (body, message_id))
    try:
        delivered = send_email(row['email'], row['subject'], body)
        status = 'sent' if delivered else 'held'
        result = {'status': status}
        if not delivered:
            result['reason'] = 'SMTP is not configured'
    except Exception:
        status = 'failed'
        result = {'status': status, 'reason': 'Email delivery failed; manual approval required to retry'}
    with connect() as db:
        db.execute('UPDATE messages SET status=?,sent_at=? WHERE id=?', (status, time.time() if status == 'sent' else None, message_id))
    return result


def execute(wf, item, scores, peers, dry=False, run_id=None):
    log = []
    failed = False
    qualified = {}
    def record(entry):
        log.append(entry)
        if run_id:
            with connect() as db:
                db.execute('UPDATE workflow_runs SET log=? WHERE id=?', (json.dumps(log), run_id))

    def compare(rule):
        field = rule['field']
        evidence = {}
        if field == 'qualified_count':
            threshold = rule.get('threshold', 70)
            ids = [p['id'] for p in peers if p['review_status'] == 'completed' and (application_scoring(p)['score'] is not None and application_scoring(p)['score'] >= threshold)]
            actual = len(ids)
            qualified[str(threshold)] = ids
            evidence = {'threshold': threshold, 'application_ids': ids}
        else:
            actual = item['source'] if field == 'source' else scores.get(field)
        matched = actual is not None and OPS[rule['operator']](actual, rule['value'])
        return {**rule, 'actual': actual, 'matched': matched, **evidence}

    def action(step):
        kind = step['action']
        if kind == 'send_email':
            tokens = {key: item[key] for key in ('first_name', 'last_name', 'job_title')}
            tokens['meeting_link'] = step.get('meeting_link', '')
            subject, body = step['subject'].format(**tokens), step['body'].format(**tokens)
            if dry:
                with connect() as db:
                    reason = 'Applicant opted out of messages' if item['opted_out'] else 'Sending is paused' if is_on(db, 'automation_paused') else None
                return {'status': 'would_create_draft' if step.get('mode', 'draft') == 'draft' else 'would_hold' if reason else 'would_send', 'reason': reason, 'subject': subject, 'body': body}
            message_id = str(uuid.uuid4())
            with connect() as db:
                db.execute("""INSERT INTO messages(id,application_id,direction,type,subject,body,status,created_at)
                    VALUES (?,?,'out','workflow',?,?,'draft',?)""", (message_id,item['id'],subject,body,time.time()))
            result = send_message(message_id) if step.get('mode', 'draft') == 'auto' else {'status': 'draft_created'}
            return {**result, 'message_id': message_id}
        if kind == 'flag_for_review':
            if not dry:
                with connect() as db:
                    db.execute('UPDATE applications SET hr_flag_reason=? WHERE id=?', (step['reason'],item['id']))
            return {'status': 'would_flag' if dry else 'flagged', 'reason': step['reason']}
        if kind == 'close_posting':
            with connect() as db:
                if dry:
                    closed = db.execute("SELECT status FROM job_postings WHERE id=?", (item['job_posting_id'],)).fetchone()['status'] == 'closed'
                else:
                    closed = not db.execute("UPDATE job_postings SET status='closed',closed_by_workflow_id=?,closed_at=? WHERE id=? AND status='open'", (wf['id'],time.time(),item['job_posting_id'])).rowcount
            return {'status': 'already_closed' if closed else 'would_close' if dry else 'closed', 'job_posting_id': item['job_posting_id'], 'caused_by_application_id': item['id'], 'qualified_applications': dict(qualified)}
        if kind == 'call_webhook':
            if dry:
                return {'status': 'would_call_webhook'}
            payload = {'event': wf['trigger'], 'workflow': {'id': wf['id'], 'name': wf['name']},
                'application': {'id': item['id'], 'source': item['source']},
                'applicant': {key: item[key] for key in ('applicant_id','first_name','last_name','email')},
                'job': {'id': item['job_posting_id'], 'title': item['job_title']}, 'scores': scores}
            raw = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
            headers = {'Content-Type': 'application/json'}
            if step.get('secret'):
                headers['X-Workflow-Signature'] = 'sha256=' + hmac.new(step['secret'].encode(),raw,hashlib.sha256).hexdigest()
            # Local/private hosts intentionally supported for self-hosted n8n. Never follow redirects.
            with httpx.Client(timeout=10, follow_redirects=False, trust_env=False) as client:
                with client.stream('POST', step['url'], content=raw, headers=headers) as response:
                    code = response.status_code
            return {'status': 'completed' if 200 <= code < 300 else 'failed', 'status_code': code}
        raise ValueError('Unknown action')

    def steps(items, prefix=''):
        nonlocal failed
        for index, step in enumerate(items):
            loc = prefix + str(index + 1)
            try:
                if step['type'] == 'condition':
                    comparisons = [compare(rule) for rule in step['if']['comparisons']]
                    matched = (all if step['if']['mode'] == 'all' else any)(r['matched'] for r in comparisons)
                    branch = 'then' if matched else 'else'
                    record({'step': loc, 'type': 'condition', 'status': 'evaluated', 'branch': branch, 'comparisons': comparisons})
                    steps(step.get(branch, []), loc + '.' + branch + '.')
                else:
                    result = action(step)
                    if result['status'] == 'failed':
                        failed = True
                    record({'step': loc, 'type': step['action'], **result})
            except Exception as exc:
                failed = True
                # URLs, secrets and response contents never enter error logs.
                record({'step': loc, 'type': step['type'], 'status': 'failed', 'error': type(exc).__name__})
    steps(wf['definition']['steps'])
    return {'status': 'failed' if failed else 'completed', 'log': log, 'dry_run': dry}


def dry_run(workflow_id, application_id):
    wf = workflow(workflow_id)
    item, scores, peers = context(application_id, wf['trigger'])
    if wf['job_posting_id'] and wf['job_posting_id'] != item['job_posting_id']:
        raise HTTPException(422, 'Application does not match this workflow posting')
    return execute(wf, item, scores, peers, dry=True)


def run_workflows(application_id, trigger):
    """Failure boundary: automation must never roll back intake or a successful review."""
    try:
        item, scores, peers = context(application_id, trigger)
        if trigger == 'review_completed' and (item['review_status'] != 'completed' or scores['score'] is None):
            return
        with connect() as db:
            workflows = [encode(r) for r in db.execute('SELECT * FROM workflows WHERE enabled=1 AND deleted_at IS NULL AND trigger=? AND (job_posting_id IS NULL OR job_posting_id=?) ORDER BY created_at,id', (trigger,item['job_posting_id']))]
        for wf in workflows:
            try:
                run_id = str(uuid.uuid4())
                snapshot = {k: wf[k] for k in ('id','name','trigger','job_posting_id','definition')}
                # Secrets are needed only for execution, never for permanent audit snapshots.
                def redact(steps):
                    for step in steps:
                        step.pop('secret', None)
                        redact(step.get('then', []))
                        redact(step.get('else', []))
                snapshot = json.loads(json.dumps(snapshot))
                redact(snapshot['definition']['steps'])
                with connect() as db:
                    db.execute("INSERT INTO workflow_runs(id,workflow_id,application_id,trigger,status,snapshot,started_at) VALUES (?,?,?,?,'running',?,?)", (run_id,wf['id'],application_id,trigger,json.dumps(snapshot),time.time()))
                result = execute(wf,item,scores,peers,run_id=run_id)
                with connect() as db:
                    db.execute('UPDATE workflow_runs SET status=?,log=?,finished_at=? WHERE id=?', (result['status'],json.dumps(result['log']),time.time(),run_id))
            except sqlite3.IntegrityError:
                continue  # Another runner claimed this event; never replay it.
            except Exception:
                logger.exception('Workflow execution failed (%s)', wf['id'])
    except Exception:
        logger.exception('Workflow dispatch failed')
