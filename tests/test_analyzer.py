"""Spreadsheet analyzer and classifier."""
import unittest

from analyzer.assess_spreadsheet import assess_rows


class StubModel:
    def predict_one(self, text):
        return "A.8.8", 0.9


def assess(**row):
    return assess_rows([{"Finding_Text": "Unpatched kernel", **row}], StubModel())[0]


class TestAnalyzer(unittest.TestCase):
    def scores(self, **row):
        result = assess(**row)
        return result["inherent_likelihood"], result["inherent_impact"]

    def test_title_comes_from_the_control_catalogue(self):
        self.assertEqual(assess()["control_name"], "Management of technical vulnerabilities")

    def test_cvss_fills_in_missing_scores(self):
        self.assertEqual(self.scores(CVSS_Base_Score="9.0"), (4, 5))
        self.assertEqual(self.scores(CVSS_Base_Score="5.0"), (3, 3))
        self.assertEqual(self.scores(CVSS_Base_Score="9.0", Likelihood="2", Impact="1"), (2, 1))

    def test_bad_scores_fall_back_or_clamp(self):
        self.assertEqual(self.scores(Likelihood="often", Impact="nan"), (3, 4))
        self.assertEqual(self.scores(Likelihood="99", Impact="-1"), (5, 1))

    def test_status_aliases(self):
        self.assertEqual(assess(Control_Status="Implemented")["control_status"], "PASSED")
        self.assertEqual(assess(Control_Status="unknown")["control_status"], "FAILED")

    def test_rows_without_a_finding_are_skipped(self):
        results = assess_rows([{"Finding_Text": " "}, {"Description": "Open port"}], StubModel())
        self.assertEqual([r["finding_id"] for r in results], ["AUD-002"])

    def test_column_names_ignore_capitalisation(self):
        row = {"description": "Open port", "ID": "F-1", "LIKELIHOOD": "2", "impact": "1", "STATUS": "passed"}
        result = assess_rows([row], StubModel())[0]
        self.assertEqual((result["finding_id"], result["control_status"]), ("F-1", "PASSED"))
        self.assertEqual((result["inherent_likelihood"], result["inherent_impact"]), (2, 1))


class TestClassifier(unittest.TestCase):
    def test_prediction_and_confidence(self):
        try:
            from ml_engine.train_model import get_trained_classifier
        except ImportError:
            self.skipTest("ML dependencies are not installed")
        control_id, confidence = get_trained_classifier().predict_one("MFA is not enforced on the admin console")
        self.assertEqual(control_id, "A.8.5")
        self.assertTrue(0 < confidence <= 1)


if __name__ == "__main__":
    unittest.main()
