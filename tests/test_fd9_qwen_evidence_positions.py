"""Post-grading checks distinguish a retrieved document, visible exact text and final context."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import fd9_qwen_release as publication
from fd9_qwen_common import digest, dump, sha


class EvidencePositionTest(unittest.TestCase):
    def test_document_visibility_and_verbatim_field_are_distinct(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(publication, "WORK", Path(tmp)):
            root = Path(tmp)
            doc, field = "fixture-A", "the exact synthetic field"
            own = {"role": "field", "event": "owner-u01", "quote": field,
                   "doc_sha256": digest(doc), "quote_sha256": sha(field.encode())}
            dump(root / "scoring/qwen-fixture-left.verified.json", {"witnesses": [own]})
            with self.assertRaises(AssertionError):
                publication.other_branch_field_position("fixture", "left", "right", own)
            dump(root / "system/validation-grades.json", {"fixture": True})

            searches = [
                {"docid": doc, "snippet": "A topical snippet."},
                {"docid": "fixture-B", "snippet": field},
            ]
            page = json.dumps({"docid": doc, "page": 1, "text": "A second page. " + field})
            wires = [
                ("search", {"text": "fixture search result", "docs": searches,
                            "request": {"args": {"query": "fixture"}}}),
                ("read_document", {"text": page, "request": {"args": {"docid": doc, "page": 1}}}),
            ]
            operations = []
            for step, (tool, receipt) in enumerate(wires, 1):
                event = "fixture-u" + str(step)
                receipt["request"]["call_id"] = event + "-native"
                dump(root / "receipts" / (event + ".json"), receipt)
                operations.append({"id": event, "ok": True, "name": tool, "step": step, "turn": step,
                                   "visible_sha256": sha(receipt["text"].encode())})
            # Only a short prefix remains in the terminal context of this fixture.
            terminal = {"history_projection": True, "items": [{"docid": doc, "verbatim_prefix": "A second page."}]}
            dump(root / "http/fixture-final.request.json", {
                "messages": [{"role": "tool", "content": json.dumps(terminal)}]
            })
            for arm, branch_ops in (("right", operations), ("no-read", operations[:1])):
                dump(root / "runs" / f"qwen-fixture-{arm}.json", {
                    "ops": branch_ops, "final": "fixture answer", "decisions": [{"id": "fixture-final"}],
                })
            hit = publication.other_branch_field_position("fixture", "left", "right", own)
            self.assertEqual(hit["first_search_returning_same_doc"]["step"], 1)
            self.assertEqual(hit["first_read_of_same_doc"]["page"], 1)
            self.assertEqual(hit["first_same_doc_observation_with_exact_quote"]["step"], 2)
            self.assertIs(hit["exact_quote_visible_in_other_final_from_same_doc"], False)

            other = publication.other_branch_field_position("fixture", "left", "no-read", own)
            self.assertIsNone(other["first_read_of_same_doc"])
            self.assertIsNone(other["first_same_doc_observation_with_exact_quote"])
            self.assertTrue(other["other_observed_exact_quote_in_any_doc"])


if __name__ == "__main__":
    unittest.main()
