"""Проверка готовности компьютера: shared/doctor.py, core/computer.md и START.md."""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import ROOT, write

from shared import doctor

OK = (3, 9, 6)


def practicum(folder):
    root = Path(folder) / "практикум"
    for name in doctor.PARTS:
        if "." in name:
            write(root / name, "")
        else:
            (root / name).mkdir(parents=True, exist_ok=True)
    return root


class DoctorTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = practicum(temporary.name)

    def examine(self, version=OK, windows=False, root=None):
        return doctor.examine(str(root or self.root), version, windows)

    def test_ready_and_leaves_nothing_behind(self):
        self.assertEqual(self.examine()["ready"], True)
        self.assertEqual(list((self.root / "projects").iterdir()), [])

    def test_old_python(self):
        for version in ((3, 8, 10), (2, 7, 18)):
            found = self.examine(version)
            self.assertFalse(found["ready"])
            self.assertIn("core/computer.md", found["problems"][0]["how"])
        self.assertTrue(self.examine((3, 15, 3))["ready"])

    def test_archive_unpacked_partly(self):
        (self.root / "shared/lesson.py").unlink()
        found = self.examine()
        self.assertFalse(found["ready"])
        self.assertIn("shared/lesson.py", found["problems"][0]["what"])
        self.assertIn("Распакуйте", found["problems"][0]["how"])
        self.assertEqual(len(found["problems"]), 1)

    def test_folder_without_permission_to_write(self):
        with patch.object(doctor.io, "open", side_effect=PermissionError):
            found = self.examine()
        self.assertFalse(found["ready"])
        self.assertIn("projects", found["problems"][0]["what"])

    def test_notes_do_not_stop_the_reader(self):
        cloud = practicum(self.root / "OneDrive")
        found = self.examine(root=cloud)
        self.assertTrue(found["ready"])
        self.assertIn("облачном", found["notes"][0])
        self.assertIn("длинный", " ".join(doctor.notes_about_folder("C:\\" + "п" * 130, True)))
        self.assertEqual(doctor.notes_about_folder("C:\\" + "п" * 130, False), [])

    def test_no_full_text_search_stops_only_one_lesson(self):
        import sqlite3

        class Weak:
            def execute(self, _):
                raise sqlite3.OperationalError("no such module: fts5")

            def close(self):
                pass
        with patch("sqlite3.connect", return_value=Weak()):
            found = self.examine()
        self.assertTrue(found["ready"])
        self.assertIn("3.3", found["notes"][0])

    def test_path_reserve_covers_the_longest_file(self):
        names = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        if names.returncode or not names.stdout:
            self.skipTest("нет списка файлов git")
        self.assertLess(max(map(len, names.stdout.splitlines())), doctor.LONGEST_INSIDE)

    def test_program_starts_on_old_python(self):
        """Иначе читатель со старым Python увидит ошибку разбора вместо объяснения."""
        source = (ROOT / "shared/doctor.py").read_text(encoding="utf-8")
        tree = ast.parse(source, feature_version=(3, 4))
        for node in ast.walk(tree):
            self.assertNotIsInstance(node, (ast.JoinedStr, ast.AnnAssign, ast.NamedExpr))
            if isinstance(node, ast.FunctionDef):
                self.assertIsNone(node.returns)
                self.assertTrue(all(arg.annotation is None for arg in node.args.args))
        self.assertNotIn("from shared", source)

    def test_command_line_prints_utf8(self):
        result = subprocess.run([sys.executable, "-B", "shared/doctor.py"], cwd=ROOT, capture_output=True, env=dict(os.environ, PYTHONIOENCODING="cp1252"))
        self.assertIn("ready", json.loads(result.stdout.decode("utf-8")))


class Instructions(unittest.TestCase):
    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8")

    def test_agent_helps_instead_of_stopping(self):
        for name in ("AGENTS.md", "core/protocol.md", "modules/start/setup.md"):
            self.assertIn("shared/doctor.py", self.read(name), name)
            self.assertIn("core/computer.md", self.read(name), name)
        self.assertNotIn("и остановись", self.read("AGENTS.md"))
        self.assertNotIn("и остановись", self.read("modules/start/setup.md"))

    def test_installation_rules(self):
        text = self.read("core/computer.md")
        for needle in ("спроси согласие", "Пароль администратора читатель вводит сам", "python.org", "Windows", "macOS", "Linux", "«в уме»"):
            self.assertIn(needle, text)
        for url in re.findall(r"https?://([^/)\s]+)", text):
            self.assertIn(url, ("docs.python.org", "www.python.org", "apps.microsoft.com"))

    def test_continue_without_a_project_is_described(self):
        """После установки Python агента перезапускают: разговора он не помнит, проекта ещё нет."""
        part = self.read("AGENTS.md").split("## «Продолжим»", 1)[1].split("\n## ", 1)[0]
        self.assertLess(part.index("ещё нет ни одного проекта"), part.index("overview"))
        text = self.read("core/computer.md")
        self.assertLess(text.index("**Перезапуск.**"), text.index("**Псевдонимы.**"))

    def test_start_page_is_linked_and_leads_to_files(self):
        self.assertIn("](START.md)", self.read("README.md"))
        text = self.read("START.md")
        for name in re.findall(r"`?([\w/]+\.md)`?", text):
            self.assertTrue((ROOT / name).is_file(), name)
        for phrase in ("«Начни практикум»", "Download ZIP", "Прочитай AGENTS.md"):
            self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
