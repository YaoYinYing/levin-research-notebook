"""Reading copies preserve source snapshots and the numeric cells behind slide charts."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pptx import Presentation
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"mcp"/"runner"))
from notebook import Notebook, NotebookError
from publication import comparison, identity, publish


class PublicationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.n = Notebook(self.work)
        self.eid = self.n.init("example", "author", "Comparison", "Do the results differ?")["experiment_id"]
        self.csv = self.work/"data.csv"
        self.csv.write_text("group,arm,value\nx,ref,1.20\nx,new,2.40\nunused,new,999\n", encoding="utf-8")
        self.table = self.n.register_artifact(self.eid, {"role": "table", "description": "Readout",
            "location": "data.csv"})["artifact_id"]
        self.n.checkpoint(self.eid, "author", "method", "Matched readings.")
        self.obs = self.n.checkpoint(self.eid, "author", "observation", "A difference.",
                                     evidence_ids=[self.table])["checkpoint_id"]
        self.section = {"heading": "A larger reading", "text": "The treatment group's reading doubled.",
            "evidence_ids": [self.obs], "comparison": {"artifact_id": self.table, "caption": "Final reading",
            "unit": "mV", "value_column": "value", "series_column": "arm",
            "series": [{"key": "ref", "label": "Reference"}, {"key": "new", "label": "Treatment"}],
            "rows": [{"label": "Trial", "where": {"group": "x"}}]}}
        self.brief = {"title": "Matched samples", "tldr": "The readings differed.",
                      "question": "What changed?", "method": "Matched samples in one trial.",
                      "sections": [self.section], "limits": "One trial."}
        self.visual = {"beneficial": False, "reason": "A small comparison table suffices",
                       "figure_ids": [], "reviewed_by": "author"}

    def finish(self, **kwargs):
        return self.n.finalize(self.eid, "success", "The readings differed.", "One trial.", self.visual, **kwargs)

    def test_finalize_primary_reader_archive_and_editable_chart(self):
        self.brief["period"] = {"start": "2025-01-01T23:00:00+08:00", "end": "2025-01-02T02:00:00+08:00"}
        report = self.finish(brief=self.brief, request_id="once")["report"]
        self.assertEqual(report["render_state"], "success", report.get("error"))
        text = (self.work/report["source_path"]).read_text()
        self.assertIn("实验起止", text)
        self.assertIn("1.20 | 2.40", text)
        self.assertNotIn(self.table, text)
        self.assertIn(self.table, (self.work/report["audit_source_path"]).read_text())
        self.assertEqual(self.finish(brief=self.brief, request_id="once")["report"]["id"], report["id"])
        deck = Presentation(self.work/report["pptx_path"])
        chart = next(s.chart for s in deck.slides[1].shapes if s.has_chart)
        self.assertEqual([list(s.values) for s in chart.series], [[1.2], [2.4]])
        self.assertTrue(PdfReader(self.work/report["pdf_path"]).outline)
        self.assertTrue(self.n.validate(self.eid)["valid"])
        self.assertTrue((self.work/report["audit_pdf_path"]).is_file())
        self.assertEqual(json.loads((self.work/report["provenance_path"]).read_text())["brief"], self.brief)
        notes = deck.slides[1].notes_slide.notes_text_frame.text
        for term in ("data.csv", "group=x", "arm=ref"):
            self.assertIn(term, notes)

    def test_portable_entry_exports_only_selected_values_and_escapes_plain_text(self):
        self.brief["title"] = "Signal <script> & control"
        self.brief["period"] = {"start": "2025-02-02T12:15:00Z", "end": "2025-02-02T12:30:00Z"}
        report = self.finish(brief=self.brief)["report"]
        entry = (self.work/report["benchling_path"]).read_text()
        self.assertIn("Signal &lt;script&gt; &amp; control", entry)
        self.assertIn("<td>1.20</td><td>2.40</td>", entry)
        data = (self.work/report["benchling_path"]).parent/"assets/comparison-1.csv"
        self.assertEqual(data.read_text().splitlines(), ["比较对象,Reference,Treatment", "Trial,1.20,2.40"])
        del self.brief["period"]
        republished = publish(self.n, [{"experiment_id": self.eid, "report_id": report["id"]}], self.brief)
        self.assertIn("实验起止　2025-02-02", (self.work/republished["source_path"]).read_text())
        receipt = json.loads((self.work/republished["provenance_path"]).read_text())
        self.assertEqual(receipt["sources"][0]["source_path"], report["audit_source_path"])
        data.write_text("edited", encoding="utf-8")
        self.assertFalse(self.n.validate(self.eid)["valid"])

    def test_pinned_revision_replay_after_correction_and_refusal_of_obsolete_evidence(self):
        before = self.finish()["report"]
        self.n.checkpoint(self.eid, "author", "observation", "Corrected reading.",
                          supersedes=self.obs, evidence_ids=[self.table])
        after = self.finish()["report"]
        source = lambda r: [{"experiment_id": self.eid, "report_id": r["id"]}]
        result = publish(self.n, source(before), self.brief)
        self.assertIn("记录时段", (self.work/result["source_path"]).read_text())
        self.assertEqual(publish(self.n, source(before), self.brief), result)
        with self.assertRaisesRegex(NotebookError, "superseded"):
            publish(self.n, source(after), self.brief)
        (self.work/result["pptx_path"]).write_bytes(b"edited")
        with self.assertRaisesRegex(NotebookError, "edited"):
            publish(self.n, source(before), self.brief)

    def test_failed_export_is_retryable_and_does_not_publish_partial_reader(self):
        with patch("reader_slides.write_slides", side_effect=ValueError("encoder failed")):
            failure = self.finish(brief=self.brief, request_id="retry")
        self.assertFalse(failure["finalized"])
        self.assertFalse((self.work/failure["report"]["source_path"]).parent.joinpath("reading").exists())
        self.assertTrue(self.finish(brief=self.brief, request_id="retry")["finalized"])

    def test_chart_checks_digest_shape_and_finite_unique_cells(self):
        source = [{"experiment_id": self.eid, "report_id": self.finish()["report"]["id"]}]
        self.csv.write_text("other data", encoding="utf-8")
        with self.assertRaisesRegex(NotebookError, "changed"):
            publish(self.n, source, self.brief)
        for rows in (b"x,new,nan", b"x,new,1\nx,new,2", b"z,new,2"):
            with self.subTest(rows=rows), self.assertRaises(NotebookError):
                comparison(self.section["comparison"], b"group,arm,value\nx,ref,1\n"+rows)

    def test_reject_overlapping_groups_and_duplicate_display_labels(self):
        spec = self.section["comparison"]
        spec["rows"].append({"label": "Different group", "where": {"group": "x"}})
        with self.assertRaisesRegex(NotebookError, "multiple comparison groups"):
            comparison(spec, self.csv.read_bytes())
        spec["rows"][1]["label"] = spec["rows"][0]["label"]
        with self.assertRaisesRegex(NotebookError, "display labels"):
            comparison(spec, self.csv.read_bytes())

    def test_no_inferred_experiment_dates_and_no_reverse_interval(self):
        self.brief["period"] = {"start": "2025-01-02T00:00:00Z", "end": "2025-01-01T00:00:00Z"}
        result = self.finish(brief=self.brief)
        self.assertFalse(result["finalized"])
        self.assertIn("precedes start", result["report"]["error"])


class IdentityTests(unittest.TestCase):
    """A reader copy must not turn an agent run into a person's work."""

    def test_agent_keeps_its_kind_and_model(self):
        self.assertEqual(identity({'implementer': {'kind': 'agent', 'name': 'Levin', 'model': 'claude'}}),
                         'Agent（Levin, 模型 claude）')

    def test_agent_without_model_still_says_agent(self):
        self.assertEqual(identity({'implementer': {'kind': 'agent', 'name': 'Levin'}}), 'Agent（Levin）')

    def test_person_is_not_labelled(self):
        self.assertEqual(identity({'implementer': {'kind': 'user', 'name': 'Yin'}}), 'Yin')

    def test_missing_implementer_renders_nothing(self):
        self.assertIsNone(identity({}))
        self.assertIsNone(identity({'implementer': {'kind': 'agent', 'name': '  '}}))
