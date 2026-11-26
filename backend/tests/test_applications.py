import base64
import io
import os
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch, MagicMock

from fastapi.testclient import TestClient
import main


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"DATABASE_PATH": self.temp.name + "/test.sqlite3", "WORDPRESS_API_KEY": "test-key-" * 8, "SMTP_HOST": "", "SMTP_FROM": ""})
        self.env.start()
        main.initialize()
        self.client = TestClient(main.app)
        self.headers = {"Authorization": "Bearer " + os.environ["WORDPRESS_API_KEY"]}
        self.data = {"first_name": "Alex", "last_name": "Morgan", "email": "Alex@example.com", "role_id": "product-designer", "consent": True, "resume_name": "cv.pdf", "resume_base64": base64.b64encode(b"%PDF-1.7 test CV").decode()}

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.temp.cleanup()

    def post(self, data=None):
        return self.client.post("/api/applications", json=self.data if data is None else data, headers=self.headers)

    def count(self, table):
        with main.connect() as db:
            return db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]

    def test_creates_record_and_acknowledgment_together(self):
        response = self.post()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["acknowledgment"], "pending")
        self.assertEqual(self.count("applicants"), 1)
        self.assertEqual(self.count("acknowledgments"), 1)
        with main.connect() as db:
            row = db.execute("SELECT * FROM applicants").fetchone()
            self.assertEqual(row["email"], "alex@example.com")
            self.assertTrue(row["resume_content"].startswith(b"%PDF-"))

    def test_duplicate_normalizes_email_and_does_not_queue_again(self):
        first = self.post().json()
        self.data["email"] = "alex@EXAMPLE.com"
        second = self.post()
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["status"], "duplicate")
        self.assertEqual(first["applicant_id"], second.json()["applicant_id"])
        self.assertEqual(self.count("acknowledgments"), 1)

    def test_same_email_can_apply_for_different_role(self):
        self.post()
        self.data["role_id"] = "frontend-engineer"
        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(self.count("applicants"), 2)

    def test_concurrent_submissions_create_one_record(self):
        def submit(_):
            return main.create_application(main.Application(**self.data))["status"]
        with ThreadPoolExecutor(max_workers=6) as executor:
            statuses = list(executor.map(submit, range(12)))
        self.assertEqual(statuses.count("created"), 1)
        self.assertEqual(self.count("applicants"), 1)
        self.assertEqual(self.count("acknowledgments"), 1)

    def test_authentication_required(self):
        self.assertEqual(self.client.post("/api/applications", json=self.data).status_code, 401)
        with patch.dict(os.environ, {"WORDPRESS_API_KEY": ""}):
            self.assertEqual(self.post().status_code, 503)
        self.assertEqual(self.count("applicants"), 0)

    def test_invalid_fields_do_not_create_records(self):
        for field, value in (("email", "invalid"), ("first_name", "   "), ("consent", False), ("consent", "true"), ("role_id", "unknown"), ("portfolio", "javascript:alert(1)"), ("first_name", "Alex\nInjected")):
            with self.subTest(field=field, value=value):
                self.assertEqual(self.post(dict(self.data, **{field: value})).status_code, 422)
        self.assertEqual(self.count("applicants"), 0)

    def test_invalid_documents_rejected(self):
        for name, content in (("cv.exe", b"%PDF-1.7"), ("cv.pdf", b"not a PDF"), ("../cv.pdf", b"%PDF-1.7"), ("cv.docx", b"not a zip"), ("cv.pdf", b"")):
            with self.subTest(name=name):
                data = dict(self.data, resume_name=name, resume_base64=base64.b64encode(content).decode())
                self.assertEqual(self.post(data).status_code, 422)
        self.assertEqual(self.post(dict(self.data, resume_base64="!bad base64!")).status_code, 422)
        self.assertEqual(self.count("applicants"), 0)

    def test_docx_structure_accepted(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml", "<document/>")
        self.assertEqual(self.post(dict(self.data, resume_name="cv.docx", resume_base64=base64.b64encode(output.getvalue()).decode())).status_code, 201)

    def test_document_size_limit(self):
        data = dict(self.data, resume_base64=base64.b64encode(b"%PDF-" + b"x" * main.MAX_CV).decode())
        self.assertEqual(self.post(data).status_code, 422)

    def test_request_size_limit(self):
        response = self.client.post("/api/applications", content=b"x" * (main.MAX_BODY + 1), headers=self.headers)
        self.assertEqual(response.status_code, 413)

    def test_unconfigured_mail_remains_queued(self):
        self.post()
        self.assertEqual(main.deliver_acknowledgments(), 0)
        with main.connect() as db:
            self.assertEqual(db.execute("SELECT state FROM acknowledgments").fetchone()[0], "pending")

    def test_acknowledgment_sent_once_on_normal_delivery(self):
        self.post()
        smtp = MagicMock()
        with patch.dict(os.environ, {"SMTP_HOST": "smtp.example.com", "SMTP_FROM": "careers@example.com"}), patch("main.smtplib.SMTP", return_value=smtp):
            self.assertEqual(main.deliver_acknowledgments(), 1)
            self.assertEqual(main.deliver_acknowledgments(), 0)
        smtp.__enter__.return_value.send_message.assert_called_once()
        mail = smtp.__enter__.return_value.send_message.call_args[0][0]
        self.assertEqual(mail["To"], "alex@example.com")
        self.assertIn("Product Designer", mail.get_content())
        self.assertIn("\n\n", mail.get_content())

    def test_smtp_failure_retries_without_new_application(self):
        self.post()
        with patch.dict(os.environ, {"SMTP_HOST": "smtp.example.com", "SMTP_FROM": "careers@example.com"}), patch("main.smtplib.SMTP", side_effect=OSError("private error")):
            self.assertEqual(main.deliver_acknowledgments(), 0)
        with main.connect() as db:
            row = db.execute("SELECT * FROM acknowledgments").fetchone()
            self.assertEqual(row["state"], "pending")
            self.assertEqual(row["attempts"], 1)
            self.assertEqual(row["last_error"], "OSError")
            self.assertGreater(row["next_attempt"], 0)
        self.assertEqual(self.count("applicants"), 1)

    def test_expired_delivery_lease_recovers(self):
        self.post()
        with main.connect() as db:
            db.execute("UPDATE acknowledgments SET state='sending', lease_until=0")
        with patch.dict(os.environ, {"SMTP_HOST": "smtp.example.com", "SMTP_FROM": "careers@example.com"}), patch("main.smtplib.SMTP"):
            self.assertEqual(main.deliver_acknowledgments(), 1)


if __name__ == "__main__":
    unittest.main()
