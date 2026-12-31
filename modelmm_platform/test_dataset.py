import json
from pathlib import Path
import tempfile
import unittest

from . import dataset, engine
from .workflows import tool_registry


def row(identity, prompt, **changes):
    return {"id": identity, "family": identity, "category": "c", "behavior": "b", "prompt": prompt,
            "target": "t", **changes}


class DatasetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "ledger.sqlite"

    def run_check(self, name="tickets-flawed", **options):
        registry = tool_registry(self.root / "a", **options)
        run = engine.create(self.path, dataset.GRAPH, {"dataset": name}, registry)
        return run, registry, {item["node"]: item for item in engine.drain(self.path, run, registry)["nodes"]}

    def test_planted_defects_are_found_and_cleaning_needs_approval(self):
        run, registry, nodes = self.run_check()
        result = nodes["assess"]["result"]
        reasons = {item["row"]: item["reason"] for item in result["remove"]}
        self.assertEqual(reasons, {
            "exact-copy": "copy of train-billing-invoice-0", "near-copy": "copy of train-billing-refund-1",
            "leaked-family": "family overlap with development",
            "leaked-prompt": "prompt overlap with development", "bad-target": "invalid target"})
        self.assertFalse(result["assessment"]["ready"])
        self.assertEqual([item["behavior"] for item in result["assessment"]["coverage_gaps"]], ["install"])
        self.assertEqual(len(result["assessment"]["conflicts"]), 1)
        self.assertEqual(nodes["save-clean"]["status"], "await_review")
        self.assertEqual(list((self.root / "a").glob("dataset-*.json")), [])
        engine.review(self.path, run, "save-clean", True, "Checked removals",
                      expected=nodes["save-clean"]["request_digest"])
        engine.drain(self.path, run, registry)
        saved, = (self.root / "a").glob("dataset-*.json")
        rows = json.loads(saved.read_text(encoding="utf-8"))["rows"]
        self.assertFalse(reasons.keys() & {item["id"] for item in rows})
        self.assertEqual(len(rows), 38 - 5)

    def test_clean_data_is_ready_and_unchanged(self):
        _, _, nodes = self.run_check("tickets-clean")
        self.assertEqual(nodes["assess"]["result"]["remove"], [])
        self.assertTrue(nodes["assess"]["result"]["assessment"]["ready"])
        self.assertEqual(nodes["save-clean"]["status"], "skipped")
        _, _, nodes = self.run_check("missing")
        self.assertEqual(nodes["profile"]["status"], "failed")

    def test_similarity_matches_brute_force(self):
        rows = dataset.example("tickets-flawed")["train"]
        for threshold in (0.2, 0.7, 1.0):
            expected = set()
            for index, left in enumerate(rows):
                for right in rows[:index]:
                    a, b = dataset.shingles(left["prompt"]), dataset.shingles(right["prompt"])
                    if len(a & b) / len(a | b) >= threshold:
                        expected.add((left["id"], right["id"]))
            self.assertEqual({item[:2] for item in dataset.similar(rows, None, threshold)}, expected)

    def test_copy_survives_when_its_original_is_removed(self):
        data = {"train": [row("a", "one two three four five", target="wrong"),
                          row("b", "one two three four five"), row("c", "one two three four five")],
                "development": [row("d", "completely different words in here")], "targets": ["t"]}
        _, _, nodes = self.run_check("x", datasets=lambda _name: data)
        removed = {item["row"] for item in nodes["assess"]["result"]["remove"]}
        self.assertEqual(removed, {"a", "c"})
        data["train"] = [row("a", "one two three four five", family="d"),
                         row("b", "one two three four five"), row("c", "one two three four five")]
        _, _, nodes = self.run_check("x", datasets=lambda _name: data)
        reasons = {item["row"]: item["reason"] for item in nodes["assess"]["result"]["remove"]}
        self.assertEqual(reasons, {"a": "family overlap with development", "c": "copy of b"})

    def test_chained_copies_keep_one_row(self):
        rows = [row(name, "alpha beta gamma delta epsilon") for name in "abc"]
        repeats, conflicts = dataset.duplicates(rows, 0.9)
        self.assertEqual([(item["row"], item["copy_of"]) for item in repeats], [("b", "a"), ("c", "a")])
        self.assertEqual(conflicts, [])

    def test_changed_dataset_stops_an_open_run(self):
        data = dataset.example("tickets-flawed")
        run, registry, nodes = self.run_check(datasets=lambda _name: data)
        engine.review(self.path, run, "save-clean", True, "Checked", expected=nodes["save-clean"]["request_digest"])
        data["train"].pop()
        self.assertEqual(engine.step(self.path, run, registry)["status"], "failed")
        self.assertEqual(list((self.root / "a").glob("dataset-*.json")), [])

    def test_invalid_rows(self):
        good = row("a", "text")
        for rows in ([], [good, good], [{**good, "prompt": " "}], [{**good, "extra": "x"}], [{**good, "target": 1}],
                     "rows"):
            with self.subTest(rows), self.assertRaises(ValueError):
                dataset.check_rows(rows)


if __name__ == "__main__":
    unittest.main()
