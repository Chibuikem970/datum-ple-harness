"""Exercise a reviewer's checkout without changing its deliverables."""

import contextlib
from io import StringIO
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
import json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verify_export import review, site_review


class ReviewerChecks(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "test"
        shutil.copytree(ROOT / "artifacts", self.folder)
        self.ifc = next(self.folder.rglob("*.ifc"))

    def test_stored_bytes(self):
        with contextlib.redirect_stdout(StringIO()) as stream:
            review(self.folder)
        self.assertIn("PASS", stream.getvalue())

    def test_changed_file(self):
        self.ifc.write_bytes(self.ifc.read_bytes() + b" ")
        with (
            contextlib.redirect_stdout(StringIO()),
            self.assertRaisesRegex(ValueError, "differs"),
        ):
            review(self.folder)

    def test_missing_file(self):
        self.ifc.unlink()
        with (
            contextlib.redirect_stdout(StringIO()),
            self.assertRaisesRegex(ValueError, "deliverable list"),
        ):
            review(self.folder)

    def test_disagreement_with_report(self):
        with (
            contextlib.redirect_stdout(StringIO()),
            self.assertRaisesRegex(ValueError, "cost differs"),
        ):
            answer = self.ifc.relative_to(self.folder).parts[0]
            text = (self.folder / answer / "final_message.md").read_text()
            data = json.JSONDecoder().raw_decode(text[text.index("{") :])[0]
            data["costs"][0] += 1
            site_review(self.ifc.read_text(), json.dumps(data))
