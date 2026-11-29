import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.main import app
from backend.models.workflows import WorkflowIn
from backend.repositories.DAL import connect, initialize
from backend.services.workflows import dry_run, run_workflows, save_workflow, send_message
from backend.services.worker import process_pending


def action(kind, **kwargs):
    return dict(type='action', action=kind, **kwargs)


def condition(field='score', value=70, then=None, otherwise=None, **kwargs):
    return {'type': 'condition', 'if': {'mode': 'all', 'comparisons': [dict(field=field, operator='>=', value=value, **kwargs)]},
            'then': then or [], 'else': otherwise or []}


EMAIL = action('send_email', subject='Meet {first_name} for {job_title}', body='Hi {first_name}, {meeting_link}', meeting_link='https://example.com/meet')
FLAG = action('flag_for_review', reason='HR review requested')


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'DATABASE_PATH': self.temp.name + '/test.sqlite3', 'WORDPRESS_API_KEY': 'workflow-test-key' * 5})
        self.env.start()
        initialize()
        self.client = TestClient(app)
        self.headers = {'Authorization': 'Bearer ' + os.environ['WORDPRESS_API_KEY']}
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.env.stop)
        self.addCleanup(self.client.close)
        self.application()

    def call(self, method, url, **kwargs):
        return self.client.request(method, url, headers=self.headers, **kwargs)

    def application(self, id='a1', score=80, message='', message_score=None, job='product-designer', review='completed'):
        with connect() as db:
            db.execute('INSERT INTO applicants(id,first_name,last_name,email,created_at) VALUES (?,?,?,?,?)', (id,'Alex','Morgan',id + '@example.com',time.time()))
            db.execute("""INSERT INTO applications(id,applicant_id,job_posting_id,cv_name,cv_file,message,consent_at,source,created_at,match_score,message_review_score,message_review_status,review_status)
                VALUES (?,?,?,'cv.pdf',X'00',? ,?,'website',?,?,?,'relevant',?)""", (id,id,job,message,time.time(),time.time(),score,message_score,review))
        return id

    def workflow(self, steps, trigger='review_completed', **kwargs):
        return save_workflow(WorkflowIn(name='Test workflow', enabled=True, trigger=trigger, definition={'steps': steps}, **kwargs))

    def rows(self, table):
        with connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM ' + table)]

    def test_threshold_branches_and_default_email_draft(self):
        wf = self.workflow([condition(then=[EMAIL], otherwise=[FLAG])])
        with patch('backend.services.workflows.send_email') as send:
            run_workflows('a1', 'review_completed')
            send.assert_not_called()
        message = self.rows('messages')[0]
        self.assertEqual(message['type'], 'workflow')
        self.assertEqual(message['status'], 'draft')
        self.assertIn('Alex', message['body'])
        self.assertIn('https://example.com/meet', message['body'])
        self.application('a2', 69)
        run_workflows('a2', 'review_completed')
        self.assertEqual(self.rows('applications')[1]['hr_flag_reason'], FLAG['reason'])
        self.assertEqual(len(self.rows('workflow_runs')), 2)
        self.assertEqual(dry_run(wf['id'], 'a1')['log'][0]['branch'], 'then')

    def test_once_only_under_concurrent_dispatch_and_rereview(self):
        self.workflow([EMAIL])
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: run_workflows('a1','review_completed'), range(8)))
        run_workflows('a1','review_completed')
        self.assertEqual(len(self.rows('messages')), 1)
        self.assertEqual(len(self.rows('workflow_runs')), 1)

    def test_pending_score_does_not_consume_review_event(self):
        self.workflow([FLAG])
        with connect() as db:
            db.execute("UPDATE applications SET message='Hello',message_review_score=NULL")
        run_workflows('a1','review_completed')
        self.assertEqual(self.rows('workflow_runs'), [])
        with connect() as db:
            db.execute('UPDATE applications SET message_review_score=90')
        run_workflows('a1','review_completed')
        self.assertEqual(len(self.rows('workflow_runs')), 1)

    def test_combined_score_uses_existing_scoring(self):
        with connect() as db:
            db.execute("UPDATE applications SET match_score=90,message='Hello',message_review_score=10")
        self.workflow([condition(then=[EMAIL], otherwise=[FLAG])])
        run_workflows('a1', 'review_completed')
        self.assertEqual(self.rows('messages'), [])
        self.assertEqual(self.rows('applications')[0]['hr_flag_reason'], FLAG['reason'])

    def test_intake_scores_are_missing_even_when_later_review_exists(self):
        self.workflow([condition(then=[EMAIL], otherwise=[FLAG])], trigger='application_received')
        run_workflows('a1','application_received')
        self.assertEqual(self.rows('messages'), [])
        self.assertEqual(json.loads(self.rows('workflow_runs')[0]['log'])[0]['comparisons'][0]['actual'], None)

    def test_scope_and_disabled_workflows(self):
        self.workflow([FLAG], job_posting_id='frontend-engineer')
        wf = self.workflow([EMAIL])
        with connect() as db:
            db.execute('UPDATE workflows SET enabled=0 WHERE id=?', (wf['id'],))
        run_workflows('a1','review_completed')
        self.assertEqual(self.rows('workflow_runs'), [])

    def test_qualified_count_closes_once_and_records_candidates(self):
        self.application('a2',70)
        self.application('a3',100,job='frontend-engineer')
        self.application('a4',69)
        wf = self.workflow([condition('qualified_count',2,then=[action('close_posting')],threshold=70)])
        run_workflows('a1','review_completed')
        posting = next(j for j in self.rows('job_postings') if j['id']=='product-designer')
        self.assertEqual(posting['status'],'closed')
        self.assertEqual(posting['closed_by_workflow_id'],wf['id'])
        log = json.loads(self.rows('workflow_runs')[0]['log'])
        self.assertEqual(set(log[-1]['qualified_applications']['70']), {'a1','a2'})
        run_workflows('a2','review_completed')
        again = next(j for j in self.rows('job_postings') if j['id']=='product-designer')
        self.assertEqual(posting['closed_at'],again['closed_at'])
        self.assertEqual(json.loads(self.rows('workflow_runs')[1]['log'])[-1]['status'],'already_closed')

    def test_dry_run_is_side_effect_free(self):
        wf = self.workflow([EMAIL,FLAG,action('close_posting'),action('call_webhook',url='http://localhost:5678/hook')])
        with patch('backend.services.workflows.send_email') as send, patch('backend.services.workflows.httpx.Client') as http:
            result = dry_run(wf['id'],'a1')
            send.assert_not_called()
            http.assert_not_called()
        self.assertEqual(len(result['log']),4)
        self.assertEqual(self.rows('messages'),[])
        self.assertEqual(self.rows('workflow_runs'),[])
        self.assertIsNone(self.rows('applications')[0]['hr_flag_reason'])
        self.assertTrue(all(j['status']=='open' for j in self.rows('job_postings')))

    def test_auto_email_and_individual_approval_obey_sending_rules(self):
        self.workflow([dict(EMAIL, mode='auto')])
        with connect() as db:
            db.execute("UPDATE settings SET value='true' WHERE key='automation_paused'")
        with patch('backend.services.workflows.send_email',return_value=True) as send:
            run_workflows('a1','review_completed')
            send.assert_not_called()
            message = self.rows('messages')[0]
            self.assertEqual(message['status'],'held')
            with connect() as db:
                db.execute("UPDATE settings SET value='false' WHERE key='automation_paused'")
                db.execute('UPDATE applicants SET opted_out=1')
            self.assertEqual(send_message(message['id'])['status'],'held')
            send.assert_not_called()
            with connect() as db:
                db.execute('UPDATE applicants SET opted_out=0')
            response = self.call('POST','/api/workflows/messages/' + message['id'] + '/approve',json={'body':'Approved body'})
            self.assertEqual(response.json()['status'],'sent')
            send.assert_called_once()
            self.assertEqual(self.call('POST','/api/workflows/messages/' + message['id'] + '/approve',json={'body':'Again'}).status_code,409)

    def test_smtp_missing_is_held_and_failure_does_not_stop_actions(self):
        self.workflow([dict(EMAIL,mode='auto'),FLAG])
        with patch('backend.services.workflows.send_email',return_value=False):
            run_workflows('a1','review_completed')
        self.assertEqual(self.rows('messages')[0]['status'],'held')
        self.application('a2')
        with patch('backend.services.workflows.send_email',side_effect=OSError('secret')) as send:
            run_workflows('a2','review_completed')
            run_workflows('a2','review_completed')
            self.assertEqual(send.call_count,1)
        self.assertEqual(self.rows('applications')[1]['hr_flag_reason'],FLAG['reason'])
        self.assertEqual(self.rows('workflow_runs')[1]['status'],'failed')
        self.assertNotIn('secret',self.rows('workflow_runs')[1]['log'])

    def test_webhook_signature_payload_and_failure_isolation(self):
        self.workflow([action('call_webhook',url='http://localhost:5678/hook',secret='shared'),FLAG])
        http = MagicMock()
        client = http.return_value.__enter__.return_value
        client.stream.return_value.__enter__.return_value.status_code = 503
        with patch('backend.services.workflows.httpx.Client',http):
            run_workflows('a1','review_completed')
            run_workflows('a1','review_completed')
        self.assertEqual(client.stream.call_count,1)
        args,kwargs = client.stream.call_args
        raw = kwargs['content']
        self.assertEqual(kwargs['headers']['X-Workflow-Signature'],'sha256=' + hmac.new(b'shared',raw,hashlib.sha256).hexdigest())
        self.assertEqual(json.loads(raw)['scores']['score'],80)
        self.assertEqual(http.call_args.kwargs,dict(timeout=10,follow_redirects=False,trust_env=False))
        self.assertEqual(self.rows('workflow_runs')[0]['status'],'failed')
        self.assertNotIn('shared',self.rows('workflow_runs')[0]['snapshot'])
        self.assertEqual(self.rows('applications')[0]['hr_flag_reason'],FLAG['reason'])

    def test_timeout_does_not_stop_other_workflows(self):
        self.workflow([action('call_webhook',url='http://localhost/hook'),FLAG])
        self.workflow([EMAIL])
        with patch('backend.services.workflows.httpx.Client',side_effect=TimeoutError('secret-url')):
            run_workflows('a1','review_completed')
        self.assertEqual(len(self.rows('workflow_runs')),2)
        self.assertEqual(len(self.rows('messages')),1)
        self.assertTrue(self.rows('applications')[0]['hr_flag_reason'])

    def test_workflow_draft_survives_ai_reply_generation(self):
        self.workflow([EMAIL])
        run_workflows('a1','review_completed')
        with connect() as db:
            db.execute("UPDATE applications SET reply_status='pending',insights_status='idle'")
            db.execute("UPDATE settings SET value='true' WHERE key='ai_enabled'")
        with patch('backend.services.worker.draft_reply',return_value={'reply':'AI draft'}):
            process_pending()
        self.assertEqual({m['type'] for m in self.rows('messages')},{'reply','workflow'})
        with patch('backend.services.applications.send_email',return_value=True):
            self.call('POST','/api/applications/a1/approve',json={'body':'Approved AI reply'})
        workflow_message = next(m for m in self.rows('messages') if m['type']=='workflow')
        self.assertEqual(workflow_message['status'],'draft')

    def test_worker_dispatches_only_after_successful_commit(self):
        self.workflow([EMAIL])
        with connect() as db:
            db.execute("UPDATE applications SET review_status='pending',insights_status='idle'")
        result = {'summary':'Summary','category':'strong_match','match_score':80,'match_evidence':'Evidence'}
        with patch('backend.services.worker.review_candidate',return_value=result):
            process_pending()
        self.assertEqual(len(self.rows('messages')),1)
        self.assertEqual(self.rows('workflow_runs')[0]['status'],'completed')

    def test_crud_auth_flags_and_permanent_audit(self):
        payload = {'name':'API workflow','trigger':'review_completed','enabled':True,'definition':{'steps':[FLAG]}}
        self.assertEqual(self.client.get('/api/workflows').status_code,401)
        created = self.call('POST','/api/workflows',json=payload)
        self.assertEqual(created.status_code,201)
        id = created.json()['id']
        self.assertEqual(self.call('PUT','/api/workflows/' + id,json=dict(payload,name='Updated')).json()['name'],'Updated')
        run_workflows('a1','review_completed')
        self.assertEqual(self.call('GET','/api/applications/a1').json()['hr_flag_reason'],FLAG['reason'])
        self.assertEqual(self.call('GET','/api/applications').json()['applications'][0]['hr_flag_reason'],FLAG['reason'])
        self.assertEqual(self.call('GET','/api/workflows/' + id + '/runs').json()['runs'][0]['status'],'completed')
        self.assertEqual(self.call('DELETE','/api/workflows/' + id).status_code,200)
        self.assertEqual(self.call('GET','/api/workflows').json()['workflows'],[])
        self.assertEqual(len(self.call('GET','/api/workflows/runs').json()['runs']),1)
        self.assertEqual(self.call('GET','/api/workflows/' + id).status_code,404)

    def test_reopen_and_validation(self):
        self.workflow([action('close_posting')])
        run_workflows('a1','review_completed')
        self.assertEqual(self.call('PUT','/api/workspace/jobs/product-designer/status',json={'status':'open'}).status_code,200)
        posting = next(j for j in self.rows('job_postings') if j['id']=='product-designer')
        self.assertEqual(posting['status'],'open')
        self.assertIsNone(posting['closed_by_workflow_id'])
        self.assertEqual(self.call('PUT','/api/workspace/jobs/missing/status',json={'status':'open'}).status_code,404)
        self.assertEqual(self.call('PUT','/api/workspace/jobs/product-designer/status',json={'status':'invalid'}).status_code,422)

    def test_invalid_definitions_and_scope_rejected(self):
        invalid = [dict(EMAIL, mode='invalid'),dict(EMAIL, subject='{email}'),dict(EMAIL, body='{first_name.__class__}'),dict(EMAIL, subject='Bad\nSubject'),dict(EMAIL, unknown=True),action('call_webhook',url='file:///etc/passwd'),action('call_webhook',url='http://user:pass@localhost/'),condition(value=True),condition('qualified_count',1,threshold=101),{'type':'unknown'}]
        for step in invalid:
            with self.subTest(step=step),self.assertRaises(ValidationError):
                self.workflow([step])
        with self.assertRaises(ValidationError):
            self.workflow([FLAG] * 101)
        nested = FLAG
        for _ in range(7):
            nested = condition(then=[nested])
        with self.assertRaises(ValidationError):
            self.workflow([nested])
        self.assertEqual(self.call('POST','/api/workflows',json={'name':'Invalid scope','trigger':'review_completed','job_posting_id':'missing','definition':{'steps':[FLAG]}}).status_code,422)

    def test_restart_marks_interrupted_runs_failed_without_replay(self):
        self.workflow([FLAG])
        run_workflows('a1','review_completed')
        with connect() as db:
            db.execute("UPDATE workflow_runs SET status='running',finished_at=NULL")
        initialize()
        initialize()
        run_workflows('a1','review_completed')
        self.assertEqual(len(self.rows('workflow_runs')),1)
        self.assertEqual(self.rows('workflow_runs')[0]['status'],'failed')
        self.assertIn('Interrupted',self.rows('workflow_runs')[0]['log'])


if __name__ == '__main__':
    unittest.main()
