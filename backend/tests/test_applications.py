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
from backend.services.ai import AIConfigError, base_url, draft_reply, review_candidate, mode, parse_review as parse_reply, mock_reply, mock_review
from backend.services.applications import create_application
from backend.services.worker import process_pending


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"DATABASE_PATH": self.temp.name + "/test.sqlite3", "WORDPRESS_API_KEY": "test-key-" * 8,
                                           "SMTP_HOST": "", "SMTP_FROM": "", "AI_API_KEY": ""})
        self.env.start()
        initialize()
        self.mock_ai = patch("backend.services.worker.review_candidate", side_effect=lambda item, knowledge: mock_review(item))
        self.mock_ai.start()
        self.addCleanup(self.mock_ai.stop)
        self.mock_drafts = patch("backend.services.worker.draft_reply", side_effect=lambda item, knowledge: mock_reply(item))
        self.mock_drafts.start()
        self.addCleanup(self.mock_drafts.stop)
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
        self.assertEqual(self.call("POST", "/api/applications/" + application_id + "/generate-reply").status_code, 200)
        self.assertEqual(process_pending(), 1)
        return application_id

    def test_saved_company_notes_reach_review_and_reply_prompts_without_blank_sections(self):
        data = {"about": "OnePeak builds web apps.", "values": "   ", "hiring_process": "Review in five days"}
        self.assertEqual(self.call("PUT", "/api/workspace/knowledge", json=data).status_code, 200)
        self.post()
        seen = []
        with patch("backend.services.worker.review_candidate", side_effect=lambda item, knowledge: seen.append(knowledge) or mock_review(item)):
            self.assertEqual(process_pending(), 1)
        self.assertEqual(len(seen), 1)
        self.assertIn("## About the company\nOnePeak builds web apps.", seen[0])
        self.assertIn("## Hiring process\nReview in five days", seen[0])
        self.assertNotIn("Company values", seen[0])
        self.assertNotIn("Northstar", seen[0])

    def test_workspace_knowledge_persists_and_reaches_worker(self):
        response = self.call("GET", "/api/workspace")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["jobs"]), 3)
        data = {"about": "About test company", "values": "Be considerate", "hiring_process": "Review in five days"}
        for _ in range(2):
            self.assertEqual(self.call("PUT", "/api/workspace/knowledge", json=data).status_code, 200)
        self.assertEqual(self.call("GET", "/api/workspace").json()["knowledge"], data)
        with connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM company_knowledge WHERE label='Company values'").fetchone()[0], 1)
            self.assertIn("Be considerate", "\n".join(row["content_md"] for row in db.execute("SELECT content_md FROM company_knowledge")))

    def test_simulation_is_isolated_and_requires_auth(self):
        sample = {"first_name": "Alex", "role_id": "frontend-engineer", "cv_text": "React TypeScript accessibility testing REST APIs responsive CSS"}
        with patch("backend.services.applications.send_email") as send:
            response = self.call("POST", "/api/workspace/simulate", json=sample)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["mode"], "mock")
            self.assertFalse(response.json()["persisted"])
            self.assertIn("Alex", response.json()["reply"])
            self.assertEqual(self.count("applications"), 0)
            self.assertEqual(self.count("messages"), 0)
            send.assert_not_called()
        self.assertEqual(self.client.post("/api/workspace/simulate", json=sample).status_code, 401)
        self.assertEqual(self.call("POST", "/api/workspace/simulate", json=dict(sample, role_id="unknown")).status_code, 422)

    def test_seed_is_idempotent_and_demo_toggle_preserves_real_applications(self):
        from backend.seed import seed_demo_data
        from contextlib import redirect_stdout
        from io import StringIO
        with patch("backend.services.applications.send_email") as send, redirect_stdout(StringIO()):
            seed_demo_data()
            seed_demo_data()
            send.assert_not_called()
        self.assertEqual(self.count("applications"), 4)
        self.assertEqual(self.count("messages"), 4)
        self.assertEqual(len(self.call("GET", "/api/applications").json()["applications"]), 4)
        self.post()
        response = self.call("PUT", "/api/settings", json={"show_demo_data": False})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["show_demo_data"])
        visible = self.call("GET", "/api/applications").json()["applications"]
        self.assertEqual(len(visible), 1)
        self.assertEqual(visible[0]["email"], "alex@example.com")
        self.assertEqual(self.count("applications"), 5)
        self.call("PUT", "/api/settings", json={"show_demo_data": True})
        self.assertEqual(len(self.call("GET", "/api/applications").json()["applications"]), 5)

    def test_resume_endpoint_returns_original_file_and_requires_auth(self):
        application_id = self.post().json()["application_id"]
        url = "/api/applications/" + application_id + "/resume"
        response = self.call("GET", url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, base64.b64decode(self.data["resume_base64"]))
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertTrue(response.headers["content-disposition"].startswith("inline;"))
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.call("GET", "/api/applications/missing/resume").status_code, 404)

    def test_resume_filename_cannot_inject_headers(self):
        application_id = self.post().json()["application_id"]
        with connect() as db:
            db.execute("UPDATE applications SET cv_name=? WHERE id=?", ('CV \"quoted\" é.pdf', application_id))
        response = self.call("GET", "/api/applications/" + application_id + "/resume")
        self.assertEqual(response.status_code, 200)
        self.assertIn("%22quoted%22", response.headers["content-disposition"])
        self.assertIn("%C3%A9", response.headers["content-disposition"])

    def test_ai_message_assessment_is_persisted_without_an_extra_call(self):
        application_id = self.post(dict(self.data, message="An essay unrelated to the job.")).json()["application_id"]
        result = mock_review({"first_name": "Alex", "job_title": "Designer", "requirements": "Figma", "cv_text": "Figma"})
        result["message_review"] = {"status": "needs_review", "score": 12, "reason": "The essay discusses a different topic and does not address the role."}
        with patch("backend.services.worker.review_candidate", return_value=result) as draft:
            self.assertEqual(process_pending(), 1)
            self.assertEqual(draft.call_count, 1)
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertTrue(detail["message_review"]["flagged"])
        self.assertEqual(detail["message_review"]["status"], "needs_review")
        self.assertEqual(detail["message_review"]["score"], 12)
        self.assertEqual(self.application(application_id)["message_review_score"], 12)
        expected_score = (detail["match_score"] * 70 + 12 * 30 + 50) // 100
        self.assertEqual(detail["scoring"]["score"], expected_score)
        listed = self.call("GET", "/api/applications").json()["applications"][0]
        self.assertEqual(listed["scoring"], detail["scoring"])
        self.assertIn("different topic", detail["message_review"]["explanation"])
        self.assertEqual(self.call("GET", "/api/applications").json()["applications"][0]["message_review_status"], "needs_review")

    def test_messages_are_not_flagged_without_an_ai_assessment(self):
        application_id = self.post(dict(self.data, message="bla bla bla blabla " * 12)).json()["application_id"]
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertFalse(detail["message_review"]["flagged"])
        self.assertEqual(detail["message_review"]["status"], "not_assessed")
        self.assertIsNone(detail["message_review"]["score"])

    def test_parser_validates_message_relevance_scores(self):
        import json
        from backend.services.ai_errors import AIResponseError
        data = {"summary": "Summary", "category": "strong_match", "match_score": 90, "match_evidence": "Evidence"}
        for score in [0, 12, 90, 100, None]:
            review = {"status": "relevant", "score": score, "reason": "Message relates to this application."}
            expected = dict(review, status="needs_review") if score is not None and score < 50 else review
            self.assertEqual(parse_reply(json.dumps(dict(data, message_review=review)))["message_review"], expected)
        for score in [-1, 101, True, "90", 1.5, float("nan"), [], {}]:
            with self.subTest(score=score), self.assertRaises(AIResponseError):
                parse_reply(json.dumps(dict(data, message_review={"status": "relevant", "score": score, "reason": "Reason"})))
        for status in ["not_provided", "not_assessed"]:
            with self.subTest(status=status), self.assertRaises(AIResponseError):
                parse_reply(json.dumps(dict(data, message_review={"status": status, "score": 80, "reason": "Reason"})))
            review = {"status": status, "score": None, "reason": "No assessment available."}
            self.assertEqual(parse_reply(json.dumps(dict(data, message_review=review)))["message_review"], review)

    def test_message_score_migration_preserves_existing_application(self):
        application_id = self.post().json()["application_id"]
        with connect() as db:
            db.execute("ALTER TABLE applications DROP COLUMN message_review_score")
            db.execute("ALTER TABLE applications DROP COLUMN cv_insights")
        initialize()
        initialize()
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertEqual(detail["first_name"], "Alex")
        self.assertIsNone(detail["message_review"]["score"])
        self.assertIsNone(detail["cv_insights"])

    def test_legacy_present_message_cannot_show_no_message_provided(self):
        application_id = self.post(dict(self.data, message="bla bla bla blabla")).json()["application_id"]
        with connect() as db:
            db.execute("UPDATE applications SET message_review_status='not_provided', message_review_reason='The message is filler text.', match_score=90 WHERE id=?", (application_id,))
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertEqual(detail["message_review"]["status"], "needs_review")
        self.assertTrue(detail["message_review"]["flagged"])
        self.assertTrue(detail["message_review"]["inconsistent"])
        self.assertIn("filler", detail["message_review"]["explanation"])
        self.assertIsNone(detail["scoring"]["score"])
        listed = self.call("GET", "/api/applications").json()["applications"][0]
        self.assertEqual(listed["message_review_status"], "needs_review")
        self.assertTrue(listed["scoring"]["message_flagged"])

    def test_failed_review_preserves_previous_message_score(self):
        application_id = self.post(dict(self.data, message="I am interested in this role.")).json()["application_id"]
        result = mock_review({"cv_text": "Figma", "requirements": "Figma"})
        result["message_review"] = {"status": "relevant", "score": 92, "reason": "The message introduces interest in the role."}
        with patch("backend.services.worker.review_candidate", return_value=result):
            self.assertEqual(process_pending(), 1)
        self.call("POST", "/api/applications/" + application_id + "/review")
        with patch("backend.services.worker.review_candidate", side_effect=RuntimeError("Review failed")):
            self.assertEqual(process_pending(), 0)
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertEqual(detail["review_status"], "failed")
        self.assertEqual(detail["message_review"]["score"], 92)

    def test_parser_validates_ai_message_assessments(self):
        import json
        from backend.services.ai_errors import AIResponseError
        data = {"summary": "Summary", "category": "strong_match", "match_score": 80, "match_evidence": "Evidence"}
        for review in [None, "bad", {"status": "reject", "reason": "Reject"}, {"status": "needs_review", "reason": ""}]:
            with self.assertRaises(AIResponseError):
                parse_reply(json.dumps(dict(data, message_review=review)))
        review = {"status": "relevant", "reason": "The message explains interest in the role."}
        self.assertEqual(parse_reply(json.dumps(dict(data, message_review=review)))["message_review"], review)

    def test_review_never_generates_a_reply(self):
        application_id = self.post().json()["application_id"]
        with patch("backend.services.worker.draft_reply") as draft:
            self.assertEqual(process_pending(), 1)
            draft.assert_not_called()
        row = self.application(application_id)
        self.assertEqual(row["review_status"], "completed")
        self.assertEqual(row["reply_status"], "idle")
        self.assertEqual(self.messages(application_id, "reply"), [])

    def test_reply_generation_never_reviews_the_candidate(self):
        application_id = self.submit_and_draft()
        before = self.application(application_id)
        self.call("POST", "/api/applications/" + application_id + "/generate-reply")
        with patch("backend.services.worker.review_candidate") as review:
            self.assertEqual(process_pending(), 1)
            review.assert_not_called()
        row = self.application(application_id)
        for key in ("ai_summary", "match_score", "match_evidence", "message_review_status", "review_status"):
            self.assertEqual(row[key], before[key])

    def test_rereview_preserves_reply_and_failure_is_independent(self):
        application_id = self.submit_and_draft()
        reply = self.messages(application_id, "reply")[0]
        self.call("POST", "/api/applications/" + application_id + "/review")
        self.assertEqual(self.call("POST", "/api/applications/" + application_id + "/review").status_code, 409)
        with patch("backend.services.worker.review_candidate", side_effect=RuntimeError("review failed")), patch("backend.services.worker.draft_reply") as draft:
            self.assertEqual(process_pending(), 0)
            self.assertEqual(process_pending(), 0)
            draft.assert_not_called()
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertEqual(detail["review_status"], "failed")
        self.assertEqual(detail["reply_status"], "completed")
        self.assertIsNotNone(detail["ai_error"])
        self.assertIsNone(detail["reply_ai_error"])
        self.assertEqual(self.messages(application_id, "reply")[0], reply)

    def test_failed_reply_preserves_previous_review_and_draft(self):
        application_id = self.submit_and_draft()
        before = self.application(application_id)
        reply = self.messages(application_id, "reply")[0]
        self.call("POST", "/api/applications/" + application_id + "/generate-reply")
        self.assertEqual(self.call("POST", "/api/applications/" + application_id + "/generate-reply").status_code, 409)
        self.assertEqual(self.call("POST", "/api/applications/" + application_id + "/approve", json={"body": "Hi"}).status_code, 409)
        with patch("backend.services.worker.draft_reply", side_effect=RuntimeError("reply failed")) as draft:
            self.assertEqual(process_pending(), 0)
            self.assertEqual(process_pending(), 0)
            self.assertEqual(draft.call_count, 1)
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertEqual(detail["reply_status"], "failed")
        self.assertEqual(detail["ai_summary"], before["ai_summary"])
        self.assertIsNotNone(detail["reply_ai_error"])
        self.assertIsNone(detail["ai_error"])
        self.assertEqual(self.messages(application_id, "reply")[0], reply)

    def test_separate_prompts_and_response_contracts(self):
        from backend.services.ai import parse_reply as parse_message
        item = {"first_name": "Alex", "job_title": "Engineer", "requirements": "React", "message": "Hello", "cv_text": "PRIVATE_CV_MARKER"}
        response = MagicMock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": '{"reply":"Hi Alex, thank you for applying."}'}}]}
        with patch.dict(os.environ, {"AI_API_KEY": "token", "AI_BASE_URL": "https://example.test/v1"}), patch("backend.services.ai.httpx.post", return_value=response) as post:
            self.assertEqual(draft_reply(item, "Hiring notes"), {"reply": "Hi Alex, thank you for applying."})
        prompt = post.call_args.kwargs["json"]["messages"]
        self.assertNotIn("PRIVATE_CV_MARKER", prompt[1]["content"])
        self.assertIn("Do not evaluate or score", prompt[0]["content"])
        self.assertEqual(parse_message('{"reply":"Email only"}'), {"reply": "Email only"})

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
        self.assertEqual(row["status"], "reviewed")
        self.assertTrue(row["ai_summary"])
        reply = self.messages(application_id, "reply")
        self.assertEqual(reply, [])

    def test_ai_failure_stops_until_manual_retry(self):
        application_id = self.post().json()["application_id"]
        with patch("backend.services.worker.review_candidate", side_effect=RuntimeError("secret detail")) as draft:
            for _ in range(5):
                self.assertEqual(process_pending(), 0)
            self.assertEqual(draft.call_count, 1)
        row = self.application(application_id)
        self.assertEqual((row["status"], row["ai_attempts"], row["last_error"]), ("failed", 1, "ai_unknown"))
        self.assertIsNone(row["next_ai_attempt_at"])
        self.assertEqual(process_pending(), 0)
        self.call("POST", "/api/applications/" + application_id + "/review")
        self.assertEqual(process_pending(), 1)
        self.assertEqual(self.application(application_id)["status"], "reviewed")

    def test_result_save_failure_does_not_repeat_paid_inference(self):
        application_id = self.submit_and_draft()
        self.call("POST", "/api/applications/" + application_id + "/generate-reply")
        with patch("backend.services.worker.uuid.uuid4", side_effect=RuntimeError("interrupted save")):
            process_pending()
        self.assertEqual(self.application(application_id)["reply_status"], "failed")
        with patch("backend.services.worker.draft_reply") as draft:
            self.assertEqual(process_pending(), 0)
            draft.assert_not_called()

    def test_legacy_queued_retries_do_not_run_and_are_cancelled_on_startup(self):
        application_id = self.post().json()["application_id"]
        with connect() as db:
            db.execute("UPDATE applications SET status='saved', ai_attempts=2, last_error='ai_timeout', next_ai_attempt_at=1 WHERE id=?", (application_id,))
        with patch("backend.services.worker.review_candidate") as draft:
            self.assertEqual(process_pending(), 0)
            draft.assert_not_called()
        initialize()
        row = self.application(application_id)
        self.assertEqual(row["status"], "failed")
        self.assertIsNone(row["next_ai_attempt_at"])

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
        self.assertEqual(parse_reply(text), {"summary": "S", "category": "unclear", "match_score": 100, "match_evidence": "- a\n- b", "message_review": {"status": "not_assessed", "reason": "Message assessment was not returned by this draft."}})
        with self.assertRaises(Exception):
            parse_reply("no json here")

    def test_parser_handles_literal_braces_without_merging_output(self):
        import json
        from backend.services.ai_errors import AIResponseError
        data = {"summary": "Worked on {design systems}", "category": "strong_match", "match_score": 80, "match_evidence": ["CV mentions React"], "reply": "Hi Alex, thank you."}
        self.assertEqual(parse_reply("Here is the result: " + json.dumps(data) + " End of response.")["summary"], data["summary"])
        with self.assertRaises(AIResponseError):
            parse_reply(json.dumps(data) + " " + json.dumps(data))

    def test_malformed_model_json_is_rejected_with_safe_diagnostics(self):
        from backend.services.ai_errors import AIResponseError
        with self.assertLogs("backend.services.ai", level="WARNING") as logs:
            with self.assertRaises(AIResponseError):
                parse_reply('{"summary": unquoted_private_candidate_text}')
        self.assertIn("reason=invalid_json", " ".join(logs.output))
        self.assertIn("column=", " ".join(logs.output))
        self.assertNotIn("unquoted_private_candidate_text", " ".join(logs.output))

    def test_parser_rejects_missing_fields_and_invalid_scores(self):
        import json
        from backend.services.ai_errors import AIResponseError
        valid = {"summary": "Summary", "category": "strong_match", "match_score": 80, "match_evidence": ["Evidence"]}
        for key in valid:
            incomplete = dict(valid)
            del incomplete[key]
            with self.assertRaises(AIResponseError):
                parse_reply(json.dumps(incomplete))
        for score in [None, True, "NaN", "Infinity", 12.5, {}, []]:
            with self.assertRaises(AIResponseError):
                parse_reply(json.dumps(dict(valid, match_score=score)))
        for evidence in [None, [], [{}], {"skill": "React"}]:
            with self.assertRaises(AIResponseError):
                parse_reply(json.dumps(dict(valid, match_evidence=evidence)))
        for content in [None, "", " ", {}, []]:
            with self.assertRaises(AIResponseError):
                parse_reply(content)

    def test_provider_output_limit_is_not_a_json_parse_error(self):
        from backend.services.ai_errors import AITruncatedResponse, error_code
        item = {"first_name": "Lena", "job_title": "Talent Partner", "requirements": "recruitment", "message": "Candidate experience is my focus.", "cv_text": "Recruiter with five years of experience"}
        response = MagicMock(status_code=200)
        response.json.return_value = {"choices": [{"finish_reason": "length", "message": {"content": '{"summary": "unfinished'}}]}
        with patch.dict(os.environ, {"AI_API_KEY": "token", "AI_BASE_URL": "https://example.test/v1"}), patch("backend.services.ai.httpx.post", return_value=response):
            with self.assertRaises(AITruncatedResponse) as caught:
                review_candidate(item, "Company notes")
        self.assertEqual(error_code(caught.exception), "ai_truncated_response")

    def test_real_ai_calls_cloudflare_workers_ai(self):
        reply = '{"summary": "S", "category": "strong_match", "match_score": 80, "match_evidence": "e", "reply": "R"}'
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {"choices": [{"message": {"content": reply}}]}
        item = {"first_name": "A", "job_title": "J", "requirements": "r", "message": "", "cv_text": "cv"}
        env = {"AI_API_KEY": "token", "AI_BASE_URL": "", "AI_MODEL": "", "CLOUDFLARE_ACCOUNT_ID": "abc123"}
        with patch.dict(os.environ, env), patch("backend.services.ai.httpx.post", return_value=response) as post:
            self.assertEqual(review_candidate(item, "notes")["match_score"], 80)
            self.assertEqual(mode(), "@cf/meta/llama-3.3-70b-instruct-fp8-fast")
        self.assertEqual(post.call_args.args[0], "https://api.cloudflare.com/client/v4/accounts/abc123/ai/v1/chat/completions")
        self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer token"})
        self.assertEqual(post.call_args.kwargs["json"]["max_tokens"], 4096)
        self.assertEqual(post.call_args.kwargs["json"]["response_format"], {"type": "json_object"})

    # --- CV insights are their own job: they can never block the assessment -------

    def insights(self):
        from backend.tests.test_cv_insights import sample_insights
        return sample_insights()

    def test_cv_insights_are_a_separate_job_with_their_own_status(self):
        application_id = self.post().json()["application_id"]
        self.assertEqual(self.call("GET", "/api/applications/" + application_id).json()["insights_status"], "pending")
        with patch("backend.services.worker.extract_insights", return_value=self.insights()) as extract:
            self.assertEqual(process_pending(), 2)  # the review and the insights, each its own task
            self.assertEqual(extract.call_count, 1)
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertEqual(detail["review_status"], "completed")
        self.assertEqual(detail["insights_status"], "completed")
        self.assertEqual(detail["cv_insights"], self.insights())
        self.assertIsNone(detail["insights_ai_error"])

    def test_failed_cv_insights_never_block_the_review(self):
        from backend.services.ai_errors import AIResponseError
        application_id = self.post().json()["application_id"]
        with patch("backend.services.worker.extract_insights", side_effect=AIResponseError("private response")):
            self.assertEqual(process_pending(), 1)
        response = self.call("GET", "/api/applications/" + application_id)
        detail = response.json()
        self.assertEqual(detail["review_status"], "completed")
        self.assertEqual(detail["status"], "reviewed")
        self.assertIsNone(detail["ai_error"])
        self.assertIsNotNone(detail["match_score"])
        self.assertEqual(detail["insights_status"], "failed")
        self.assertEqual(detail["insights_ai_error"]["code"], "ai_invalid_response")
        self.assertIsNone(detail["cv_insights"])
        self.assertNotIn("private response", response.text)

    def test_failed_review_never_blocks_cv_insights(self):
        from backend.services.ai_errors import AIResponseError
        application_id = self.post().json()["application_id"]
        with patch("backend.services.worker.review_candidate", side_effect=AIResponseError("bad")), \
                patch("backend.services.worker.extract_insights", return_value=self.insights()):
            self.assertEqual(process_pending(), 1)
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertEqual(detail["review_status"], "failed")
        self.assertEqual(detail["insights_status"], "completed")
        self.assertEqual(detail["cv_insights"], self.insights())

    def test_insights_can_be_retried_alone_and_keep_the_previous_result(self):
        from backend.services.ai_errors import AIResponseError
        application_id = self.post().json()["application_id"]
        with patch("backend.services.worker.extract_insights", return_value=self.insights()):
            process_pending()
        before = self.application(application_id)
        self.assertEqual(self.call("POST", "/api/applications/" + application_id + "/insights").json(), {"status": "pending", "task": "insights"})
        self.assertEqual(self.call("POST", "/api/applications/" + application_id + "/insights").status_code, 409)
        with patch("backend.services.worker.extract_insights", side_effect=AIResponseError("bad")):
            self.assertEqual(process_pending(), 0)
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertEqual(detail["insights_status"], "failed")
        self.assertEqual(detail["cv_insights"], self.insights())  # a failed retry keeps the last good result
        after = self.application(application_id)
        for column in ("review_status", "reply_status", "status", "ai_summary", "match_score", "ai_attempts", "last_error"):
            self.assertEqual(after[column], before[column], column)
        self.assertEqual(self.call("POST", "/api/applications/missing/insights").status_code, 404)

    def test_insights_migration_marks_existing_results_completed(self):
        application_id = self.post().json()["application_id"]
        with connect() as db:
            db.execute("UPDATE applications SET cv_insights=? WHERE id=?", ('{"gaps": []}', application_id))
            for column in ("insights_status", "insights_attempts", "insights_error"):
                db.execute("ALTER TABLE applications DROP COLUMN " + column)
        initialize()
        initialize()
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertEqual(detail["insights_status"], "completed")
        self.assertEqual(detail["cv_insights"], {"gaps": []})

    def test_review_does_not_ask_for_or_depend_on_cv_insights(self):
        item = {"first_name": "A", "job_title": "J", "requirements": "r", "message": "", "cv_text": "cv"}
        # A model that still returns a broken insights block must not fail the review.
        reply = '{"summary": "S", "category": "strong_match", "match_score": 80, "match_evidence": "e", "message_review": {"status": "not_provided", "score": null, "reason": "none"}, "cv_insights": {"nonsense": true}}'
        response = MagicMock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": reply}}]}
        with patch.dict(os.environ, {"AI_API_KEY": "token", "AI_BASE_URL": "https://example.test/v1"}), patch("backend.services.ai.httpx.post", return_value=response) as post:
            result = review_candidate(item, "notes")
        self.assertEqual(result["match_score"], 80)
        self.assertNotIn("cv_insights", result)
        self.assertNotIn("cv_insights", post.call_args.kwargs["json"]["messages"][0]["content"])

    def test_every_ai_prompt_asks_for_english_output(self):
        from backend.services import ai
        for name in ("REVIEW_PROMPT", "INSIGHTS_PROMPT", "REPLY_PROMPT"):
            with self.subTest(prompt=name):
                self.assertIn("English", getattr(ai, name))
        # Verbatim excerpts cannot be translated or the source check would fail.
        self.assertIn("evidence excerpts stay in the original language", ai.INSIGHTS_PROMPT)

    def test_extract_insights_is_its_own_request_and_checks_the_cv(self):
        import json
        from backend.services.ai import extract_insights
        from backend.services.ai_errors import AIResponseError
        insights = self.insights()
        insights["gaps"][0]["evidence"] = ""  # a gap is something the CV lacks, so it has no quote
        insights["latest_activity"]["evidence"] = "Engineer, 2024-Present"  # the model typed a hyphen for the CV's en dash
        item = {"first_name": "A", "job_title": "J", "requirements": "r", "message": "I am excited about the role",
                "cv_text": "5 years of professional experience. Engineer, 2024" + chr(0x2013) + "Present. Task board built with React."}
        response = MagicMock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": json.dumps({"cv_insights": insights})}}]}
        with patch.dict(os.environ, {"AI_API_KEY": "token", "AI_BASE_URL": "https://example.test/v1"}), patch("backend.services.ai.httpx.post", return_value=response) as post:
            result = extract_insights(item)
            self.assertEqual(result["gaps"][0]["evidence"], "")
            self.assertEqual(post.call_count, 1)
            self.assertIn("cv_insights", post.call_args.kwargs["json"]["messages"][0]["content"])
            self.assertNotIn("match_score", post.call_args.kwargs["json"]["messages"][0]["content"])
            # Filler text can make a model loop: cap the answer, and bound the message it is shown.
            self.assertLessEqual(post.call_args.kwargs["json"]["max_tokens"], 1500)
            long_message = dict(item, message="bla " * 2000)
            with self.assertRaises(AIResponseError):  # its sentiment quote is not in the shortened message
                extract_insights(long_message)
            sent = post.call_args.kwargs["json"]["messages"][1]["content"]
            self.assertLess(len(sent), 1500 + len(item["cv_text"]) + 200)
            item["cv_text"] = "A CV that never mentions those facts"
            with self.assertRaises(AIResponseError):
                extract_insights(item)

    def test_real_ai_without_endpoint_fails_clearly_and_explicit_url_wins(self):
        item = {"first_name": "A", "job_title": "J", "requirements": "r", "message": "", "cv_text": "cv"}
        with patch.dict(os.environ, {"AI_API_KEY": "token", "AI_BASE_URL": "", "CLOUDFLARE_ACCOUNT_ID": ""}):
            with self.assertRaises(AIConfigError):
                review_candidate(item, "notes")
        with patch.dict(os.environ, {"AI_BASE_URL": "https://example.test/v1/", "CLOUDFLARE_ACCOUNT_ID": "abc123"}):
            self.assertEqual(base_url(), "https://example.test/v1")

    def test_provider_errors_are_classified_before_parsing_response(self):
        from backend.services.ai_errors import AIProviderError, error_code
        item = {"first_name": "A", "job_title": "J", "requirements": "r", "message": "", "cv_text": "cv"}
        for status, code in [(401, "ai_auth"), (403, "ai_auth"), (429, "ai_rate_limit"), (503, "ai_unavailable"), (404, "ai_configuration")]:
            response = MagicMock(status_code=status)
            with patch.dict(os.environ, {"AI_API_KEY": "token", "AI_BASE_URL": "https://example.test/v1"}), patch("backend.services.ai.httpx.post", return_value=response):
                with self.assertRaises(AIProviderError) as caught:
                    review_candidate(item, "notes")
                self.assertEqual(error_code(caught.exception), code)
                response.json.assert_not_called()

    def test_invalid_ai_payload_and_timeout_have_safe_codes(self):
        import httpx
        from backend.services.ai_errors import AIResponseError, error_code
        item = {"first_name": "A", "job_title": "J", "requirements": "r", "message": "", "cv_text": "cv"}
        for payload in [{"choices": []}, {"choices": [{"message": {"content": "not json"}}]}, {"choices": [{"message": {"content": '{"summary":"S","reply":""}'}}]}]:
            response = MagicMock(status_code=200)
            response.json.return_value = payload
            with patch.dict(os.environ, {"AI_API_KEY": "token", "AI_BASE_URL": "https://example.test/v1"}), patch("backend.services.ai.httpx.post", return_value=response):
                with self.assertRaises(AIResponseError) as caught:
                    review_candidate(item, "notes")
                self.assertEqual(error_code(caught.exception), "ai_invalid_response")
        self.assertEqual(error_code(httpx.ReadTimeout("private URL")), "ai_timeout")

    def test_configuration_failure_stops_retries_and_retry_clears_error(self):
        application_id = self.post().json()["application_id"]
        with patch("backend.services.worker.review_candidate", side_effect=AIConfigError("private credential detail")):
            process_pending()
        row = self.application(application_id)
        self.assertEqual(row["status"], "failed")
        self.assertIsNone(row["next_ai_attempt_at"])
        response = self.call("GET", "/api/applications/" + application_id)
        error = response.json()["ai_error"]
        self.assertEqual(error["code"], "ai_configuration")
        self.assertFalse(error["retrying"])
        self.assertNotIn("private credential detail", response.text)
        self.call("POST", "/api/applications/" + application_id + "/review")
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertIsNone(detail["ai_error"])
        self.assertEqual(detail["ai_attempts"], 0)

    def test_invalid_response_never_retries_and_legacy_error_is_readable(self):
        from backend.services.ai_errors import AIResponseError
        application_id = self.post().json()["application_id"]
        with patch("backend.services.worker.review_candidate", side_effect=AIResponseError("private response")) as draft:
            process_pending()
            process_pending()
            self.assertEqual(draft.call_count, 1)
        detail = self.call("GET", "/api/applications/" + application_id).json()
        self.assertFalse(detail["ai_error"]["retrying"])
        self.assertEqual(detail["ai_error"]["code"], "ai_invalid_response")
        self.assertIsNone(detail["ai_error"]["retry_at"])
        with connect() as db:
            db.execute("UPDATE applications SET last_error='JSONDecodeError', status='failed' WHERE id=?", (application_id,))
        error = self.call("GET", "/api/applications/" + application_id).json()["ai_error"]
        self.assertFalse(error["retrying"])
        self.assertEqual(error["title"], "AI returned unreadable output")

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

    def test_regenerate_replaces_only_reply_after_success(self):
        application_id = self.submit_and_draft()
        before = self.application(application_id)
        old_reply = self.messages(application_id, "reply")[0]
        self.assertEqual(self.call("POST", "/api/applications/" + application_id + "/generate-reply").json(), {"status": "pending", "task": "reply"})
        self.assertEqual(self.messages(application_id, "reply")[0]["id"], old_reply["id"])
        self.assertEqual(process_pending(), 1)
        self.assertEqual(self.application(application_id)["ai_summary"], before["ai_summary"])
        self.assertNotEqual(self.messages(application_id, "reply")[0]["id"], old_reply["id"])
        self.call("POST", "/api/applications/" + application_id + "/approve", json={"body": "Hi"})
        self.assertEqual(self.call("POST", "/api/applications/" + application_id + "/generate-reply").status_code, 409)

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
