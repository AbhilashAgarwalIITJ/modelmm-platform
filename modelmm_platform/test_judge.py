import unittest

from . import judge


def answer(text, sources=("E1",), answered=True):
    return {"answer": text, "sources": list(sources), "answered": answered}


EVIDENCE = [{"id": "E1", "result": {"text": "dataset access needs a named owner and purpose"}}]


class GroundingTests(unittest.TestCase):
    def test_counts_supported_and_unsupported_words(self):
        result = judge.grounding(answer("dataset access needs an owner"), EVIDENCE)
        self.assertGreater(result["score"], 0.7)
        bad = judge.grounding(answer("refunds take fourteen business days"), EVIDENCE)
        self.assertEqual(bad["score"], 0.0)
        self.assertIn("refunds", bad["unsupported"])

    def test_uncited_evidence_does_not_support(self):
        result = judge.grounding(answer("owner purpose", sources=[]), EVIDENCE)
        self.assertEqual(result["score"], 0.0)


class CalibrationTests(unittest.TestCase):
    def test_threshold_maximizes_agreement(self):
        scored = [(0.9, 1), (0.8, 1), (0.2, 0), (0.1, 0)]
        result = judge.calibrate(scored)
        self.assertTrue(0.2 < result["threshold"] <= 0.8)
        self.assertEqual(result["agreement"]["accuracy"], 1.0)
        self.assertTrue(result["trustworthy"])
        self.assertEqual(result["disagreements"], [])

    def test_reports_disagreements_and_distrust(self):
        scored = [(0.9, 0), (0.2, 1), (0.8, 0), (0.3, 1)]
        result = judge.calibrate(scored)
        self.assertLess(result["agreement"]["cohen_kappa"], 0.5)
        self.assertTrue(result["disagreements"])
        with self.assertRaises(ValueError):
            judge.calibrate([(0.5, 1)])

    def test_agreement_metrics(self):
        stats = judge.agreement({"tp": 5, "fp": 0, "tn": 5, "fn": 0})
        self.assertEqual((stats["accuracy"], stats["cohen_kappa"], stats["precision"]), (1.0, 1.0, 1.0))


class JudgeTests(unittest.TestCase):
    def test_keyword_judge_and_case_runner(self):
        cases = [
            {"name": "good", "expects": ["owner", "purpose"], "acceptable": 1},
            {"name": "ungrounded", "expects": ["owner"], "acceptable": 0},
            {"name": "abstain", "expects": ["owner"], "acceptable": 0},
            {"name": "good2", "expects": ["access", "owner"], "acceptable": 1},
        ]
        answers = {
            "good": answer("dataset access needs a named owner and purpose"),
            "ungrounded": answer("unrelated invented claim about timelines"),
            "abstain": answer("cannot answer", sources=[], answered=False),
            "good2": answer("dataset access owner"),
        }
        result = judge.judge_cases(cases, lambda case: {**answers[case["name"]], "evidence": EVIDENCE},
                                   judge.KeywordJudge())
        by_case = {row["case"]: row for row in result["cases"]}
        self.assertEqual(by_case["good"]["judge_label"], 1)
        self.assertEqual(by_case["abstain"]["judge_label"], 0)
        self.assertEqual(by_case["ungrounded"]["judge_label"], 0)
        self.assertTrue(result["trustworthy"])
        self.assertIn("threshold", result)


if __name__ == "__main__":
    unittest.main()


class JudgeEvalTests(unittest.TestCase):
    def test_bundled_judge_is_trustworthy_on_the_agent_cases(self):
        from .judge_eval import run
        summary = run()
        self.assertGreaterEqual(summary["agreement"]["accuracy"], 0.8)
        self.assertTrue(summary["trustworthy"])
        # Grounding flags a loosely worded answer whose prose is not literally in the evidence.
        self.assertIn("budget", summary["weak_grounding"])
