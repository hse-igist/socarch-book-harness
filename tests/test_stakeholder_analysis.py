"""Урок раздела 4.3 «Анализ стейкхолдеров».

Класс PracticumTests и общие приёмы перенесены из tests/test_practicum.py авторского практикума: пути и запуск
приведены к общему практикуму, проверки те же. Ниже проверки общего практикума. Программы запускаются отдельными
процессами, поэтому их имена (fetch, show) не мешают другим разделам.
"""
import csv
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from helpers import ROOT

import build
from shared import topics

ID = "stakeholder-analysis"
M = ROOT / "modules" / ID
INBOX = ROOT / "inbox" / "stakeholder-analysis-practicum"  # папка inbox не хранится в репозитории
FETCH = f"modules/{ID}/scripts/fetch.py"
SHOW = f"modules/{ID}/scripts/show.py"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


ROUTE = read_json(M / "lesson.json")
SEED = M / ROUTE["seed"]
CASE = read_json(SEED / "case.json")
EARLY = [r for r in CASE["records"] if r["date"] <= "2025-05-12"]
STATEMENTS = [r for r in EARLY if r["kind"] == "statement"]

# Python загружает sitecustomize при запуске каждой команды. Даже попытка
# подключения или преждевременного чтения дела прерывает команду.
GUARD = """
import os
import sys

def guard(event, args):
    if event.startswith("socket."):
        raise SystemExit("Unexpected network access")
    if event == "open" and os.getenv("BLOCK_CASE") and str(args[0]).endswith("case.json"):
        raise SystemExit("Unexpected access to case.json")

sys.addaudithook(guard)
"""


class LessonCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / "sitecustomize.py").write_text(GUARD, encoding="utf-8")
        self.project = root / "Пробное занятие"
        self.folder = self.project / "practice" / ROUTE["module"]

    def command(self, *args, error=False, block_case=False):
        env = dict(os.environ, PYTHONPATH=str(self.project.parent), BLOCK_CASE="1" if block_case else "")
        result = subprocess.run(
            [sys.executable, "-B", *args], cwd=ROOT, env=env, timeout=30,
            capture_output=True, encoding="utf-8", stdin=subprocess.DEVNULL,
        )
        if error:
            self.assertNotEqual(result.returncode, 0, args)
            message = (result.stderr + result.stdout).strip()
            self.assertEqual(len(message.splitlines()), 1, message)
            self.assertRegex(message, "[А-Яа-яЁё]")
            return message
        self.assertEqual(result.returncode, 0, f"{args}\n{result.stderr}\n{result.stdout}")
        return json.loads(result.stdout)

    def lesson(self, *args, **options):
        return self.command("shared/lesson.py", "--project", self.project, "--module", ID, *args, **options)

    def profile(self, slot, view, *args, **options):
        return self.command(
            FETCH, "--project", self.project, "--step", "profile",
            "--slot", slot, "--view", view, *args, **options,
        )

    def complete(self, step, **options):
        path = self.folder / "reports" / f"assessment-{step['id']}.json"
        trial = {
            "learner_response": "Пробный ответ для проверки работы урока.",
            "checks": {code: f"Пробное свидетельство по {code}" for code in step["criteria"]},
        }
        path.write_text(json.dumps(trial, ensure_ascii=False), encoding="utf-8")
        return self.lesson("complete", "--step", step["id"], "--assessment", path, **options)

    def card_commands(self, step):
        card = (M / step["guide"]).read_text(encoding="utf-8")
        for code in step["criteria"]:
            self.assertIn(f"`{code}`", card)
        commands = re.findall(r"^```\n(python modules/[^\n]+)\n```$", card, re.MULTILINE)
        script = FETCH if step.get("dataset") else SHOW
        self.assertEqual(len(commands), 2 if step.get("dataset") else 1, step["guide"])
        for line in commands:
            args = shlex.split(line.replace("<папка проекта>", "PROJECT"))
            self.assertEqual(args[:2], ["python", script])
            self.assertEqual(args[args.index("--step") + 1], step["id"])
            project = args.index("--project") + 1
            self.assertEqual(args[project], "PROJECT")
            args[project] = str(self.project)
            yield args[1:]

    def check_slice(self, run, dataset, slot, expected):
        self.assertEqual(run["mode"], "seed")
        paths = {key: self.folder / value for key, value in run["files"].items()}
        directory = paths["raw"].parent
        self.assertEqual(directory.parent, self.folder / "sources" / dataset)
        self.assertRegex(directory.name, rf"^{slot}-.{{12}}$")
        for key, name in (("raw", "response.json"), ("table", "table.csv"), ("source", "source.json")):
            self.assertEqual(paths[key], directory / name)
            self.assertEqual(run["sha256"][key], hashlib.sha256(paths[key].read_bytes()).hexdigest())
        raw = read_json(paths["raw"])
        self.assertCountEqual(raw["records"], expected)
        self.assertEqual(raw["as_of"], run["parameters"]["as_of"])
        with paths["table"].open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertCountEqual([row[0] for row in rows[1:]], [r["id"] for r in expected])
        source = read_json(paths["source"])
        self.assertEqual(source["row_count"], len(expected))
        self.assertEqual(source["parameters"], run["parameters"])
        self.assertEqual(source["mode"], run["mode"])
        self.assertIsNone(source["http_status"])
        self.assertEqual(source["raw_sha256"], run["sha256"]["raw"])
        self.assertEqual(source["table_sha256"], run["sha256"]["table"])

    def compare(self, step, before, after):
        first, second = self.card_commands(step)
        self.command(*first)
        result = self.command(*second)
        runs = self.lesson("status")["runs"]
        self.check_slice(runs["baseline"], step["dataset"], "baseline", before)
        self.check_slice(runs["revision"], step["dataset"], "revision", after)
        added = {r["id"] for r in after} - {r["id"] for r in before}
        self.assertCountEqual(result["сравнение"]["добавлены"], added)
        return runs

    def advance(self, step, following):
        self.assertEqual(self.complete(step)["state"], "awaiting_advance")
        progress = self.lesson("advance")
        self.assertEqual(progress["state"], "in_progress")
        self.assertEqual(progress["current"], following)


class PracticumTests(LessonCase):
    """Проверки автора."""

    def test_case(self):
        actors = {actor["id"] for actor in CASE["actors"]}
        self.assertEqual(len(actors), len(CASE["actors"]))
        self.assertEqual(len(actors), 8)
        records = CASE["records"]
        self.assertCountEqual([r["id"] for r in records], [f"D{i:02}" for i in range(1, 22)])
        self.assertEqual((len(STATEMENTS), len(EARLY)), (7, 16))
        for record in records:
            with self.subTest(document=record["id"]):
                self.assertLessEqual(date.fromisoformat(record["date"]), date(2025, 5, 15))
                self.assertIn(record["kind"], {"statement", "action", "meeting", "mandate"})
                self.assertIn(record["actor"], actors)
                if record["target"]:
                    self.assertIn(record["target"], actors)
                self.assertTrue(set(record["members"]) <= actors)
                self.assertTrue(record["title"].strip() and record["text"].strip())

    def test_full_lesson_from_cards(self):
        profile, matrix, priority = ROUTE["steps"]
        self.assertEqual(self.lesson("start")["current"], profile)
        self.assertFalse((self.folder / "README.md").exists())
        self.assertEqual(read_json(self.folder / "case.json"), CASE)
        saved = self.compare(profile, STATEMENTS, EARLY)

        self.advance(profile, matrix)
        show, = self.card_commands(matrix)
        shown = self.command(*show, block_case=True)
        self.assertFalse(self.lesson("status")["runs"])
        for slot, run in saved.items():
            self.assertEqual(shown[slot]["parameters"], run["parameters"])
            table = self.folder / run["files"]["table"]
            with table.open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(shown[slot]["таблица"], list(csv.DictReader(stream)))
        html = (self.folder / "matrix.html").read_text(encoding="utf-8")
        self.assertIn("D16", html)
        for doc in CASE["records"]:
            if doc not in EARLY:
                self.assertNotIn(doc["id"], html)

        self.advance(matrix, priority)
        self.compare(priority, EARLY, CASE["records"])
        progress = self.complete(priority)
        self.assertEqual(progress["state"], "finished")
        self.assertEqual([s["step"] for s in progress["completed"]], ["profile", "matrix", "priority"])
        self.assertEqual(self.lesson("status"), progress)

    def test_rejected_queries_never_read_case_or_change_files(self):
        self.lesson("start")

        def reject(slot, view, *args):
            status = self.lesson("status")
            before = {p: p.read_bytes() if p.is_file() else None for p in self.folder.rglob("*")}
            self.profile(slot, view, *args, error=True, block_case=True)
            self.assertEqual(set(self.folder.rglob("*")), set(before))
            for path, data in before.items():
                if data is not None:
                    self.assertEqual(path.read_bytes(), data)
            self.assertEqual(self.lesson("status"), status)

        reject("revision", "all")
        reject("baseline", "statements", "--mode", "live")
        self.profile("baseline", "statements", "--mode", "auto")
        reject("revision", "statements")
        reject("revision", "all", "--as-of", "2025-05-15")

    def test_changed_case_rejected(self):
        self.lesson("start")
        copy = self.folder / "case.json"
        copy.write_bytes(copy.read_bytes() + b"\n")
        self.assertIn(copy.name, self.profile("baseline", "statements", error=True))
        self.assertFalse(self.lesson("status")["runs"])

    def test_resume_and_detect_changed_result(self):
        step = self.lesson("start")["current"]
        self.profile("baseline", "statements", "--mode", "seed")
        self.profile("revision", "all", "--mode", "seed")
        saved = self.lesson("status")
        notes = self.folder / "Справка.md"
        notes.write_text("Пробная пометка", encoding="utf-8")
        self.assertEqual(self.lesson("start")["runs"], saved["runs"])
        self.assertEqual(notes.read_text(encoding="utf-8"), "Пробная пометка")
        table = self.folder / saved["runs"]["revision"]["files"]["table"]
        table.write_bytes(table.read_bytes() + b"\n")
        self.assertIn(table.name, self.complete(step, error=True))
        self.assertEqual(self.lesson("status"), saved)
        self.profile("baseline", "statements")
        self.assertNotIn("revision", self.lesson("status")["runs"])
        self.profile("revision", "all")
        self.assertEqual(self.complete(step)["state"], "awaiting_advance")


class HarnessTests(LessonCase):
    """Проверки общего практикума."""

    def test_module_passes_check(self):
        errors, _ = build.check(ROOT)
        self.assertEqual([e for e in errors if ID in e], [])
        entry = next(e for e in build.load_book(ROOT) if e["id"] == ID)
        self.assertEqual((entry["section"], entry["status"], entry["title"]), ("4.3", "open", ROUTE["title"]))

    def test_topic_is_found(self):
        book = build.load_book(ROOT)
        for query in ("Начни практикум по теме Анализ стейкхолдеров", "4.3", "стейкхолдеров"):
            self.assertEqual([e["id"] for e in topics.find_topic(book, query)], [ID], query)

    @unittest.skipUnless(INBOX.is_dir(), "архив автора не хранится в репозитории")
    def test_cards_differ_from_authors_only_in_commands(self):
        self.assertEqual(read_json(INBOX / "lesson.json"), ROUTE)
        for step in ROUTE["steps"]:
            ours = (M / step["guide"]).read_text(encoding="utf-8")
            ours = ours.replace(f"python modules/{ID}/scripts/", "python scripts/").replace("<папка проекта>", f"results/practice/{ID}")
            self.assertEqual(ours, (INBOX / step["guide"]).read_text(encoding="utf-8"))
        for name in ("case.json", "Справка.md", "README.md"):
            self.assertEqual((SEED / name).read_bytes(), (INBOX / "examples/square" / name).read_bytes())

    def test_no_traces_of_standalone_practicum(self):
        for path in [*(M / "lessons").glob("*.md"), *(M / "scripts").glob("*.py"), M / "module.md"]:
            text = path.read_text(encoding="utf-8")
            for old in ("results/", "python scripts/", "lesson.py", "RESULTS", '"snapshot"'):
                self.assertNotIn(old, text, f"{path.name}: {old}")

    def test_lesson_folder_is_accepted_too(self):
        """У автора программы получали папку урока: такая команда тоже работает."""
        self.lesson("start")
        self.assertEqual(self.command(FETCH, "--project", self.folder, "--step", "profile", "--slot", "baseline",
                                      "--view", "statements")["mode"], "seed")

    def test_project_is_required_and_must_be_started(self):
        self.command(FETCH, "--step", "profile", "--slot", "baseline", "--view", "statements", error=True)
        self.assertIn("начните", self.profile("baseline", "statements", error=True))
        self.assertFalse(self.project.exists())

    def test_passport_points_into_the_section(self):
        self.lesson("start")
        result = self.profile("baseline", "statements")
        self.assertIn("условн", result["дело"].lower())
        source = read_json(self.folder / self.lesson("status")["runs"]["baseline"]["files"]["source"])
        self.assertEqual((source["mode"], source["data_kind"]), ("seed", "synthetic"))
        for field in ("data_page", "documentation", "terms", "snapshot_file"):
            self.assertTrue((ROOT / source[field]).is_file(), field)

    def test_matrix_step_without_workbook_is_not_a_dead_end(self):
        """Движок не проверяет, что тетрадь создана; третий шаг от неё не зависит."""
        profile, matrix, _ = ROUTE["steps"]
        self.lesson("start")
        self.profile("baseline", "statements")
        self.profile("revision", "all")
        self.advance(profile, matrix)
        self.complete(matrix)
        self.lesson("advance")
        self.assertFalse((self.folder / "matrix.html").exists())
        self.command(FETCH, "--project", self.project, "--step", "priority", "--slot", "baseline", "--as-of", "2025-05-12")

    def test_workbook_is_offline(self):
        html = (M / "scripts/workbook.html").read_text(encoding="utf-8")
        for needle in ("http://", "https://", "fetch(", "XMLHttpRequest", "localStorage", "src="):
            self.assertNotIn(needle, html)


if __name__ == "__main__":
    unittest.main()
