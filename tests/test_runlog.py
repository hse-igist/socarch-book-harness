import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401
from shared.runlog import corpus_version, write_run_record


class RunLogTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.proj = Path(self._tmp.name) / "мой проект"
        self.proj.mkdir()

    def test_record(self):
        p = write_run_record(self.proj, {
            "module": "ai-text-coding", "mode": "script", "model": "m-1",
            "processed": 30, "rejected": 1, "params": "температура 0",
            "inputs": {"кодировочная книга": "codebook-v1.md", "инструкция": "annotate-v1.md"},
        })
        t = p.read_text(encoding="utf-8")
        self.assertEqual(p.parent, self.proj / "logs")
        self.assertRegex(p.name, r"^\d{8}-\d{6}-ai-text-coding\.md$")
        for s in ("Раздел: ai-text-coding", "Способ: скрипт", "Модель и версия: m-1", "Обработано: 30",
                  "Отклонено проверками: 1", "Параметры: температура 0",
                  "Входные версии: кодировочная книга codebook-v1.md; инструкция annotate-v1.md"):
            self.assertIn(s, t)
        self.assertRegex(t, r"Дата прогона: \d{4}-\d{2}-\d{2} \d{2}:\d{2}")

    def test_missing_required(self):
        with self.assertRaises(ValueError) as c:
            write_run_record(self.proj, {"module": "x"})
        self.assertIn("mode", str(c.exception))

    def test_unknown_mode(self):
        with self.assertRaises(ValueError):
            write_run_record(self.proj, {"module": "x", "mode": "magic", "model": "m"})

    def test_no_overwrite(self):
        rec = {"module": "x", "mode": "agent", "model": "m", "date": "2026-11-20 14:05"}
        a = write_run_record(self.proj, rec)
        b = write_run_record(self.proj, rec)
        self.assertNotEqual(a, b)
        self.assertEqual(len(list((self.proj / "logs").iterdir())), 2)
        self.assertIn("Способ: агент в диалоге", a.read_text(encoding="utf-8"))


class CorpusVersionTest(unittest.TestCase):
    """Параграфы 2.7 и 3.1: номер версии корпуса входит в запись о прогоне."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.proj = Path(self._tmp.name)
        (self.proj / "corpus").mkdir()
        self.texts = self.proj / "corpus/texts.csv"
        self.texts.write_text("id,text\n1,а\n", encoding="utf-8")

    def fix(self):
        (self.proj / "corpus/version.json").write_text(json.dumps(
            {"версия": "1.0", "sha256": hashlib.sha256(self.texts.read_bytes()).hexdigest()}, ensure_ascii=False), encoding="utf-8")

    def test_version_of_the_corpus_file(self):
        self.assertEqual(corpus_version(self.proj, self.texts), "версия не указана")
        self.fix()
        self.assertEqual(corpus_version(self.proj, self.texts), "версия 1.0")

    def test_changed_corpus_is_not_passed_off_as_the_version(self):
        self.fix()
        self.texts.write_text("id,text\n1,б\n", encoding="utf-8")
        self.assertIn("изменён после фиксации", corpus_version(self.proj, self.texts))

    def test_sample_is_named(self):
        self.fix()
        self.assertIn("sample.csv", corpus_version(self.proj, self.proj / "gold/sample.csv"))



if __name__ == "__main__":
    unittest.main()
