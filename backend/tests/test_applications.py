import base64
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.models.application import Application
from backend.repositories.consts import MAX_BODY
from backend.repositories.DAL import connect, initialize
from backend.services.ai import AIConfigError, base_url, draft_reply, mode, parse_reply
from backend.services.applications import create_application
from backend.services.worker import process_pending


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"DATABASE_PATH": self.temp.name + "/test.sqlite3", "WORDPRESS_API_KEY": "test-key-" * 8,
                                           "SMTP_HOST": "", "SMTP_FROM": "", "AI_API_KEY": ""})
        self.env.start()
        initialize()
        self.client = TestClient(app)
        self.headers = {"Authorization": "Bearer " + os.environ["WORDPRESS_API_KEY"]}
        self.data = {"first_name": "Alex", "last_name": "Morgan", "email": "Alex@example.com", "role_id": "product-designer",
                     "consent": True, "resume_name": "cv.pdf", "resume_base64": base64.b64encode(b"%PDF-1.7 test CV").decode()}

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.temp.cleanup()

    def post(self, data=None):
        return self.client.post("/api/applications", json=self.data if data is None else data, headers=self.headers)

    def call(self, method, url, **kwargs):
        return self.client.request(method, url, headers=self.headers, **kwargs)

    def count(self, table):
        with connect() as db:
            return db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]

    def application(self, application_id):
        with connect() as db:
            return dict(db.execute("SELECT * FROM applications WHERE id=?", (application_id,)).fetchone())

    def messages(self, application_id, type=None):
        with connect() as db:
            rows = db.execute("SELECT * FROM messages WHERE application_id=? ORDER BY rowid", (application_id,)).fetchall()
        return [dict(row) for row in rows if type is None or row["type"] == type]

    def submit_and_draft(self):
        application_id = self.post().json()["application_id"]
        self.assertEqual(process_pending(), 1)
        return application_id

    # --- intake ---------------------------------------------------------------

    def test_saves_application_and_sends_acknowledgment(self):
        response = self.post()
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["status"], "created")
        self.assertEqual(self.count("applicants"), 1)
        self.assertEqual(self.application(body["application_id"])["status"], "saved")
        ack = self.messages(body["application_id"])
        self.assertEqual([(m["type"], m["status"], m["generated_by_ai"]) for m in ack], [("ack", "sent", 0)])

    def test_duplicate_returns_existing_application(self):
        first = self.post().json()
        second = self.post(dict(self.data, email="  ALEX@example.com "))
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["status"], "duplicate")
        self.assertEqual(second.json()["application_id"], first["application_id"])
        self.assertEqual(self.count("applications"), 1)
        self.assertEqual(self.count("messages"), 1)

    def test_same_person_can_apply_to_another_role(self):
        self.post()
        self.assertEqual(self.post(dict(self.data, role_id="frontend-engineer")).status_code, 201)
        self.assertEqual(self.count("applicants"), 1)
        self.assertEqual(self.count("applications"), 2)

    def test_concurrent_retries_create_one_application(self):
        with ThreadPoolExecutor(5) as pool:
            results = list(pool.map(lambda _: create_application(Application(**self.data))["status"], range(5)))
        self.assertEqual(results.count("created"), 1)
        self.assertEqual(self.count("applications"), 1)

    def test_rejects_unknown_role_and_invalid_cv(self):
        self.assertEqual(self.post(dict(self.data, role_id="ceo")).status_code, 422)
        self.assertEqual(self.post(dict(self.data, resume_base64=base64.b64encode(b"not a pdf").decode())).status_code, 422)
        self.assertEqual(self.post(dict(self.data, resume_base64="***")).status_code, 422)
        self.assertEqual(self.count("applications"), 0)

    def test_validation_errors_do_not_echo_the_cv(self):
        response = self.post(dict(self.data, email="not-an-email"))
        self.assertEqual(response.status_code, 422)
        self.assertNotIn(self.data["resume_base64"], response.text)

    def test_requires_api_key(self):
        self.assertEqual(self.client.post("/api/applications", json=self.data).status_code, 401)
        self.assertEqual(self.client.get("/api/applications").status_code, 401)
        self.assertEqual(self.client.get("/api/settings", headers={"Authorization": "Bearer wrong"}).status_code, 401)
        with patch.dict(os.environ, {"WORDPRESS_API_KEY": "short"}):
            self.assertEqual(self.post().status_code, 503)

    def test_rejects_oversized_body(self):
        response = self.client.post("/api/applications", content=b"x" * (MAX_BODY + 1), headers=self.headers)
        self.assertEqual(response.status_code, 413)

    # --- AI outage: the heart of the demo ---------------------------------------

    def test_ai_off_keeps_application_saved_and_drafts_after_it_is_back(self):
        self.assertEqual(self.call("PUT", "/api/settings", json={"ai_enabled": False}).json()["ai_enabled"], False)
        application_id = self.post().json()["application_id"]
        self.assertEqual(process_pending(), 0)
        self.assertEqual(self.application(application_id)["status"], "saved")
        listed = self.call("GET", "/api/applications").json()["applications"]
        self.assertEqual([a["status"] for a in listed], ["saved"])  # visible to HR while the AI is off

        self.call("PUT", "/api/settings", json={"ai_enabled": True})
        self.assertEqual(process_pending(), 1)
        row = self.application(application_id)
        self.assertEqual(row["status"], "drafted")
        self.assertTrue(row["ai_summary"])
        reply = self.messages(application_id, "reply")
        self.assertEqual([(m["status"], m["generated_by_ai"]) for m in reply], [("draft", 1)])

    def test_ai_error_keeps_application_and_retries_later(self):
        application_id = self.post().json()["application_id"]
        with patch("backend.services.worker.draft_reply", side_effect=RuntimeError("secret detail")):
            self.assertEqual(process_pending(), 0)
        row = self.application(application_id)
        self.assertEqual((row["status"], row["ai_attempts"], row["last_error"]), ("saved", 1, "RuntimeError"))
        self.assertEqual(process_pending(), 1)
        row = self.application(application_id)
        self.assertEqual((row["status"], row["last_error"]), ("drafted", None))

    def test_marks_failed_after_too_many_attempts(self):
        application_id = self.post().json()["application_id"]
        with patch("backend.services.worker.MAX_AI_ATTEMPTS", 2), \
                patch("backend.services.worker.draft_reply", side_effect=RuntimeError):
            process_pending()
            process_pending()
            process_pending()
        row = self.application(application_id)
        self.assertEqual((row["status"], row["ai_attempts"]), ("failed", 2))

    def test_mock_ai_scores_cv_against_requirements(self):
        application_id = self.post().json()["application_id"]
        with connect() as db:
            db.execute("UPDATE applications SET cv_text=? WHERE id=?",
                       ("Product designer. Figma, user research, prototyping, design systems, accessibility.", application_id))
        process_pending()
        row = self.application(application_id)
        self.assertEqual(row["ai_category"], "strong_match")
        self.assertIn("figma", row["match_evidence"])

    def test_parse_reply_accepts_fenced_json_and_cleans_values(self):
        text = 'Sure!\n```json\n{"summary": "S", "category": "great", "match_score": 250, "match_evidence": ["a", "b"], "reply": "R"}\n```'
        self.assertEqual(parse_reply(text), {"summary": "S", "category": "unclear", "match_score": 100, "match_evidence": "a\nb", "reply": "R"})
        with self.assertRaises(Exception):
            parse_reply("no json here")

    def test_real_ai_calls_cloudflare_workers_ai(self):
        reply = '{"summary": "S", "category": "strong_match", "match_score": 80, "match_evidence": "e", "reply": "R"}'
        response = MagicMock()
        response.json.return_value = {"choices": [{"message": {"content": reply}}]}
        item = {"first_name": "A", "job_title": "J", "requirements": "r", "message": "", "cv_text": "cv"}
        env = {"AI_API_KEY": "token", "AI_BASE_URL": "", "AI_MODEL": "", "CLOUDFLARE_ACCOUNT_ID": "abc123"}
        with patch.dict(os.environ, env), patch("backend.services.ai.httpx.post", return_value=response) as post:
            self.assertEqual(draft_reply(item, "notes")["match_score"], 80)
            self.assertEqual(mode(), "@cf/meta/llama-3.3-70b-instruct-fp8-fast")
        self.assertEqual(post.call_args.args[0], "https://api.cloudflare.com/client/v4/accounts/abc123/ai/v1/chat/completions")
        self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer token"})
        self.assertEqual(post.call_args.kwargs["json"]["max_tokens"], 1024)

    def test_real_ai_without_endpoint_fails_clearly_and_explicit_url_wins(self):
        item = {"first_name": "A", "job_title": "J", "requirements": "r", "message": "", "cv_text": "cv"}
        with patch.dict(os.environ, {"AI_API_KEY": "token", "AI_BASE_URL": "", "CLOUDFLARE_ACCOUNT_ID": ""}):
            with self.assertRaises(AIConfigError):
                draft_reply(item, "notes")
        with patch.dict(os.environ, {"AI_BASE_URL": "https://example.test/v1/", "CLOUDFLARE_ACCOUNT_ID": "abc123"}):
            self.assertEqual(base_url(), "https://example.test/v1")

    # --- human review and sending rules ------------------------------------------

    def test_approve_sends_the_edited_reply(self):
        application_id = self.submit_and_draft()
        response = self.call("POST", "/api/applications/" + application_id + "/approve", json={"body": "Edited by HR"})
        self.assertEqual(response.json(), {"status": "sent"})
        self.assertEqual(self.application(application_id)["status"], "sent")
        reply = self.messages(application_id, "reply")[0]
        self.assertEqual((reply["status"], reply["body"]), ("sent", "Edited by HR"))
        self.assertIsNotNone(reply["sent_at"])

    def test_approve_needs_a_draft(self):
        application_id = self.post().json()["application_id"]
        self.assertEqual(self.call("POST", "/api/applications/" + application_id + "/approve", json={"body": "x"}).status_code, 409)
        self.assertEqual(self.call("POST", "/api/applications/missing/approve", json={"body": "x"}).status_code, 404)

    def test_paused_or_opted_out_holds_the_message(self):
        application_id = self.submit_and_draft()
        url = "/api/applications/" + application_id + "/approve"
        self.call("PUT", "/api/settings", json={"automation_paused": True})
        self.assertEqual(self.call("POST", url, json={"body": "Hi"}).json(), {"status": "held", "reason": "Sending is paused"})
        self.assertEqual((self.application(application_id)["status"], self.messages(application_id, "reply")[0]["status"]), ("approved", "held"))

        self.call("PUT", "/api/settings", json={"automation_paused": False})
        self.call("POST", "/api/applications/" + application_id + "/opt-out", json={"opted_out": True})
        self.assertEqual(self.call("POST", url, json={"body": "Hi"}).json()["status"], "held")

        self.call("POST", "/api/applications/" + application_id + "/opt-out", json={"opted_out": False})
        self.assertEqual(self.call("POST", url, json={"body": "Hi"}).json(), {"status": "sent"})
        self.assertEqual(self.application(application_id)["status"], "sent")

    def test_regenerate_discards_the_draft_and_requeues(self):
        application_id = self.submit_and_draft()
        self.assertEqual(self.call("POST", "/api/applications/" + application_id + "/regenerate").json(), {"status": "saved"})
        self.assertEqual(self.messages(application_id, "reply"), [])
        self.assertEqual(process_pending(), 1)
        self.call("POST", "/api/applications/" + application_id + "/approve", json={"body": "Hi"})
        self.assertEqual(self.call("POST", "/api/applications/" + application_id + "/regenerate").status_code, 409)

    def test_detail_returns_messages_and_unknown_id_is_404(self):
        application_id = self.submit_and_draft()
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertEqual(detail["job_title"], "Product Designer")
        self.assertEqual([m["type"] for m in detail["messages"]], ["ack", "reply"])
        self.assertFalse(detail["opted_out"])
        self.assertEqual(self.call("GET", "/api/applications/missing").status_code, 404)

    # --- email ---------------------------------------------------------------------

    def test_sends_acknowledgment_through_smtp_when_configured(self):
        smtp = MagicMock()
        smtp.__enter__.return_value = smtp
        with patch.dict(os.environ, {"SMTP_HOST": "smtp.example.com", "SMTP_FROM": "careers@example.com"}), \
                patch("backend.services.emailing.smtplib.SMTP", return_value=smtp):
            self.assertEqual(self.post().status_code, 201)
        self.assertEqual(smtp.send_message.call_count, 1)
        mail = smtp.send_message.call_args[0][0]
        self.assertEqual((mail["To"], mail["Subject"]), ("alex@example.com", "We received your application"))

    def test_smtp_failure_marks_message_failed_but_keeps_application(self):
        with patch.dict(os.environ, {"SMTP_HOST": "smtp.example.com", "SMTP_FROM": "careers@example.com"}), \
                patch("backend.services.emailing.smtplib.SMTP", side_effect=OSError("private error")):
            response = self.post()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.messages(response.json()["application_id"])[0]["status"], "failed")
        self.assertEqual(self.count("applications"), 1)


if __name__ == "__main__":
    unittest.main()
