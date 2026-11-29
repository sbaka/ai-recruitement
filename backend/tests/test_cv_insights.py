import copy
import unittest

from backend.services.ai_errors import AIResponseError
from backend.services.cv_insights import parse_insights, ground_insights


def sample_insights():
    return {
        "experience": {"years": 5, "evidence": "5 years of professional experience", "confidence": "high"},
        "latest_activity": {"label": "Engineer, 2024–Present", "evidence": "Engineer, 2024–Present", "confidence": "high"},
        "projects": [{"name": "Task board", "description": "Built a React task board.", "evidence": "Task board built with React"}],
        "sentiment": {"label": "positive", "confidence": "medium", "evidence": "I am excited about the role"},
        "gaps": [{"kind": "requirement", "title": "Accessibility experience", "evidence": "No accessibility work is described.", "question": "Could you share an example of accessibility work?"}],
    }


class CvInsightsTests(unittest.TestCase):
    def test_valid_and_legacy_insights(self):
        self.assertEqual(parse_insights(sample_insights()), sample_insights())
        self.assertIsNone(parse_insights(None))

    def test_a_gap_may_have_no_quote_because_the_cv_lacks_the_fact(self):
        value = sample_insights()
        value["gaps"][0]["evidence"] = ""
        self.assertEqual(parse_insights(value)["gaps"][0]["evidence"], "")
        for key in ("title", "question"):
            broken = copy.deepcopy(value)
            broken["gaps"][0][key] = " "
            with self.subTest(key=key), self.assertRaises(AIResponseError):
                parse_insights(broken)

    def test_malformed_insights_are_rejected(self):
        invalid = [[], {}, {"experience": None}]
        for field, key, values in [
            ("experience", "years", [True, -1, 101, float("nan"), "5"]),
            ("experience", "confidence", ["certain", 99, []]),
            ("latest_activity", "label", [12, ""]),
            ("sentiment", "label", ["unserious", "anxious"]),
        ]:
            for value in values:
                data = copy.deepcopy(sample_insights())
                data[field][key] = value
                invalid.append(data)
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(AIResponseError):
                parse_insights(value)

    def test_grounded_quotes_accept_whitespace_and_case_differences(self):
        value = sample_insights()
        ground_insights(value, "5 YEARS of professional experience\nEngineer, 2024–Present\nTask board built with React", "I am excited about the role.")

    def test_grounded_quotes_survive_typographic_punctuation(self):
        # Models routinely quote "2022 – aujourd'hui" back as "2022 - aujourd'hui".
        # Real CVs use en dashes, curly apostrophes, non-breaking spaces and ellipses.
        cv = "Freelance 2022 – aujourd’hui\nMenus numériques par QR code… et NFC\nEn poste depuis mai 2026 — aujourd’hui"
        value = sample_insights()
        value["experience"]["evidence"] = "2022 - aujourd'hui"
        value["latest_activity"] = {"label": "En poste", "evidence": "mai 2026 - aujourd'hui", "confidence": "medium"}
        value["projects"][0]["evidence"] = "Menus numériques par QR code... et NFC"
        ground_insights(value, cv, "I am excited about the role")

    def test_punctuation_normalising_does_not_accept_different_text(self):
        value = sample_insights()
        value["experience"]["evidence"] = "2021 - aujourd'hui"
        with self.assertRaises(AIResponseError):
            ground_insights(value, "Freelance 2022 – aujourd’hui", "I am excited about the role")

    def test_invented_cv_or_message_evidence_is_rejected(self):
        value = sample_insights()
        with self.assertRaises(AIResponseError):
            ground_insights(value, "A CV without those facts", "I am excited about the role")
        cv = " ".join([value["experience"]["evidence"], value["latest_activity"]["evidence"], value["projects"][0]["evidence"]])
        with self.assertRaises(AIResponseError):
            ground_insights(value, cv, "An unrelated message")

    def test_absent_message_never_has_a_sentiment(self):
        value = sample_insights()
        cv = " ".join([value["experience"]["evidence"], value["latest_activity"]["evidence"], value["projects"][0]["evidence"]])
        ground_insights(value, cv, " ")
        self.assertEqual(value["sentiment"], {"label": "not_assessed", "confidence": "not_assessed", "evidence": ""})

    def test_unknown_facts_and_empty_collections_are_valid(self):
        value = {"experience": {"years": None, "evidence": "", "confidence": "not_assessed"}, "latest_activity": {"label": None, "evidence": "", "confidence": "not_assessed"}, "projects": [], "sentiment": {"label": "not_assessed", "confidence": "not_assessed", "evidence": ""}, "gaps": []}
        self.assertEqual(parse_insights(value), value)


if __name__ == "__main__":
    unittest.main()
