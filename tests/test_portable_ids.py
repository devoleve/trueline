import tempfile
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath

from trueline_gate.ingest import doc_id
from trueline_gate.regress import snapshot


class PortableIdsTest(unittest.TestCase):
    def test_existing_posix_ids_on_both_platforms(self):
        for path in (PurePosixPath, PureWindowsPath):
            self.assertEqual(doc_id(path("folder/note.md")), "d1e23a79d53")
            self.assertEqual(doc_id(path("note.md")), "de748fec835")

    def test_nested_corpus_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            notes = Path(tmp) / "notes"
            (notes / "folder").mkdir(parents=True)
            note = notes / "folder/note.md"
            note.write_text("Retention is 121 days.\n", encoding="utf-8")
            state = Path(tmp) / "state"
            self.assertEqual(snapshot(notes, state)["digest"], "0e95fdc2615e")
