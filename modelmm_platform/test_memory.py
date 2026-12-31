import time
import unittest
from pathlib import Path
import tempfile

from . import memory
from .redaction import redact, scrub


class RedactionTests(unittest.TestCase):
    def test_masks_common_identifiers(self):
        text, found = redact("mail a@b.com or call +1 415 555 2671 card 4111 1111 1111 1111 ip 10.0.0.1")
        for kind in ("email", "phone", "card", "ipv4"):
            self.assertIn(f"[{kind}]", text)
        self.assertNotIn("a@b.com", text)
        self.assertEqual(found["email"], 1)

    def test_scrub_walks_structures_and_counts(self):
        value, totals = scrub({"a": ["x@y.com", {"b": "z@w.com"}], "n": 5})
        self.assertEqual(value["a"][0], "[email]")
        self.assertEqual(value["n"], 5)
        self.assertEqual(totals["email"], 2)


class MemoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.memory = memory.Memory(Path(temp.name) / "m.sqlite")

    def test_namespaces_isolate_and_write_redacts(self):
        self.memory.write("tenant-a", "semantic", "dataset access needs a named owner, mail a@b.com")
        self.memory.write("tenant-b", "semantic", "unrelated note about access")
        notes = self.memory.recall("tenant-a", "dataset access owner")
        self.assertEqual(len(notes), 1)
        self.assertIn("[email]", notes[0].text)
        self.assertEqual(self.memory.recall("tenant-b", "dataset"), [])
        for bad in (("BAD NS", "semantic"), ("ok", "unknown")):
            with self.assertRaises(ValueError):
                self.memory.write(*bad, "x")

    def test_recall_ranks_overlap_and_recency(self):
        old = self.memory.write("t", "episodic", "billing refund policy details")["id"]
        time.sleep(0.01)
        self.memory.write("t", "episodic", "billing refund recent update")
        ranked = self.memory.recall("t", "billing refund", half_life_hours=1e-9)
        self.assertEqual(ranked[0].text, "billing refund recent update")
        self.assertEqual(self.memory.recall("t", "nonexistent terms here"), [])
        self.assertGreaterEqual(len(self.memory.recall("t", "billing", kinds={"episodic"})), 1)

    def test_working_memory_is_bounded(self):
        for index in range(30):
            self.memory.write("t", "working", f"step {index}", limit=10)
        notes = self.memory.recall("t", "step", limit=50)
        self.assertEqual(len(notes), 10)
        self.assertIn("step 29", {note.text for note in notes})
        self.assertNotIn("step 0", {note.text for note in notes})

    def test_consolidation_folds_old_episodes_into_a_summary(self):
        for index in range(25):
            self.memory.write("t", "episodic", f"Access reviews expire after 30 days. Note {index}.", ["reviews"])
        result = self.memory.consolidate("t", "reviews", keep=20)
        self.assertEqual(result["folded"], 5)
        summaries = [note for note in self.memory.recall("t", "expire reviews", limit=50)
                     if note.kind == "semantic"]
        self.assertEqual(len(summaries), 1)
        self.assertIn("30 days", summaries[0].text)
        self.assertIsNone(self.memory.consolidate("t", "reviews", keep=20))

    def test_compression_is_bounded_and_cites(self):
        for index in range(20):
            self.memory.write("t", "semantic", f"policy clause {index} " + "x" * 200)
        notes = self.memory.recall("t", "policy clause", limit=20)
        packed = memory.compress(notes, budget=600)
        self.assertLessEqual(len(packed["context"]), 700)
        self.assertEqual(len(packed["sources"]), packed["notes"])
        self.assertTrue(all(tag.startswith("M") for tag in packed["sources"]))


if __name__ == "__main__":
    unittest.main()
