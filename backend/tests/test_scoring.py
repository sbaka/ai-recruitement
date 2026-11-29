import unittest
import os
from unittest.mock import patch

from backend.services.scoring import application_scoring, message_assessment
from backend.services.ai import review_candidate
from backend.services.ai_errors import AIResponseError


class ScoringTests(unittest.TestCase):
    def score(self, **changes):
        item = {"match_score": 90, "message": "An application message", "message_review_status": "needs_review", "message_review_score": 12}
        return application_scoring(dict(item, **changes))

    def test_filler_message_weighs_down_application_score(self):
        score = self.score()
        self.assertEqual(score["score"], 67)
        self.assertTrue(score["message_flagged"])
        self.assertEqual((score["cv_weight"], score["message_weight"]), (70, 30))

    def test_relevant_message_contributes_and_zero_is_a_real_score(self):
        self.assertEqual(self.score(message_review_status="relevant", message_review_score=90)["score"], 90)
        self.assertEqual(self.score(match_score=0, message_review_score=0)["score"], 0)
        self.assertTrue(self.score(message_review_status="relevant", message_review_score=12)["message_flagged"])

    def test_unassessed_message_never_gets_an_invented_score(self):
        for status in ("not_assessed", "not_provided", "needs_review"):
            with self.subTest(status=status):
                score = self.score(message_review_status=status, message_review_score=None)
                self.assertIsNone(score["score"])
                self.assertTrue(score["message_provided"])

    def test_optional_absent_message_uses_cv_only(self):
        score = self.score(message=" \n ")
        self.assertEqual(score["score"], 90)
        self.assertEqual((score["cv_weight"], score["message_weight"]), (100, 0))
        self.assertFalse(score["message_flagged"])
        self.assertIsNone(score["message_score"])
        self.assertIsNone(self.score(match_score=None, message="")["score"])

    def test_present_message_cannot_be_reported_as_absent(self):
        self.assertEqual(message_assessment("bla bla bla", "not_provided", None), ("needs_review", None))
        self.assertEqual(message_assessment("", "needs_review", 12), ("not_provided", None))

    def test_fresh_ai_response_cannot_claim_a_supplied_message_is_absent(self):
        item = {"first_name": "Alex", "job_title": "Engineer", "requirements": "React", "cv_text": "React", "message": "bla bla bla"}
        result = {"message_review": {"status": "not_provided", "score": None, "reason": "No message."}}
        with patch.dict(os.environ, {"AI_API_KEY": "test-key"}), patch("backend.services.ai._complete", return_value=result):
            with self.assertRaises(AIResponseError):
                review_candidate(item, "")

    def test_empty_optional_message_never_gets_a_provider_score(self):
        item = {"first_name": "Alex", "job_title": "Engineer", "requirements": "React", "cv_text": "React", "message": " \n "}
        result = {"message_review": {"status": "needs_review", "score": 12, "reason": "Filler."}}
        with patch.dict(os.environ, {"AI_API_KEY": "test-key"}), patch("backend.services.ai._complete", return_value=result):
            review = review_candidate(item, "")["message_review"]
        self.assertEqual(review["status"], "not_provided")
        self.assertIsNone(review["score"])


if __name__ == "__main__":
    unittest.main()
