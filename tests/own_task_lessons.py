"""Общие проверки уроков О. Антопкина (2.2, 2.6 и вторая часть 3.4): одинаковые программы, разные наборы и методы.

Перенесены из tests/test_practicum.py авторских практикумов: пути и запуск приведены к общему практикуму.
Программы запускаются отдельными процессами, поэтому их имена не мешают другим разделам.
"""
import csv
import hashlib
import json
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from helpers import ROOT

import build
from shared import topics


class LessonChecks:
    ID = SECTION = AUTHORS = ""
    DEMO = "examples/demo"
    INPUT = "input.json"  # место набора внутри папки урока

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.module = ROOT / "modules" / self.ID
        self.inbox = ROOT / "inbox" / f"{self.AUTHORS}-practicum"  # папка inbox не хранится в репозитории
        self.project = Path(tmp.name) / "projects" / "Проект с пробелами"
        self.folder = self.project / "practice" / self.ID
        self.route = self.read(self.module / "lesson.json")
        self.demo = self.read(self.module / self.DEMO / "input.json")

    def read(self, path):
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))

    def command(self, *args, fail=False):
        result = subprocess.run([sys.executable, "-B", *map(str, args)], cwd=ROOT, capture_output=True, encoding="utf-8")
        if fail:
            self.assertNotEqual(result.returncode, 0)
            return json.loads(result.stderr)["error"]
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def lesson(self, *args, **kwargs):
        return self.command("shared/lesson.py", "--project", self.project, "--module", self.ID, *args, **kwargs)

    def script(self, name, *args, **kwargs):
        return self.command(f"modules/{self.ID}/scripts/{name}.py", "--project", self.project, *args, **kwargs)

    def commands(self, step):
        text = (self.module / step["guide"]).read_text(encoding="utf-8")
        for code in step["criteria"]:
            self.assertIn(f"`{code}`", text)
        found = re.findall(r"^python (modules/[^\n]+)", text, re.M)
        self.assertEqual(len(found), 2)
        return [shlex.split(line.replace("<папка проекта>", f"'{self.project}'").replace("<папка урока>", f"'{self.folder}'")) for line in found]

    def begin(self):
        return self.lesson("start")

    def save(self, data):
        self.project.mkdir(parents=True, exist_ok=True)
        path = self.project / "Свои данные.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def own_data(self):
        raise NotImplementedError

    def review(self, data):
        return self.read(Path(self.script("work", "--input", self.save(data))["folder"]) / "checks.json")

    def walkthrough(self, own):
        status = self.begin()
        if own:
            self.script("prepare", "--input", self.save(self.own_data()))
        self.assertFalse((self.folder / "README.md").exists())
        for step in self.route["steps"]:
            self.assertEqual(status["current"]["id"], step["id"])
            for command in self.commands(step):
                info = self.command(*command)
                self.assertEqual((info["source"], info["mode"]),
                                 ("Материалы читателя", "snapshot") if own else ("Условный учебный набор", "seed"))
                paths = {k: self.folder / v for k, v in info["files"].items()}
                passport = self.read(paths["source"])
                self.assertEqual(passport["mode"], info["mode"])
                self.assertTrue((ROOT / passport["documentation"]).is_file())
                for key in ("raw", "table", "input"):
                    self.assertEqual(hashlib.sha256(paths[key].read_bytes()).hexdigest(), passport[key + "_sha256"])
                with paths["table"].open(encoding="utf-8-sig", newline="") as stream:
                    self.assertEqual(len(list(csv.DictReader(stream))), passport["row_count"])
            path = self.folder / "reports" / f"assessment-{step['id']}.json"
            answer = {"learner_response": "Пробная реплика для проверки переходов.", "checks": {}}
            path.write_text(json.dumps(answer), encoding="utf-8")
            complete = ["complete", "--step", step["id"], "--assessment", path]
            self.lesson(*complete, fail=True)
            answer["checks"] = {k: "Пробная реплика" for k in step["criteria"]}
            path.write_text(json.dumps(answer), encoding="utf-8")
            status = self.lesson(*complete)
            if status["state"] == "awaiting_advance":
                status = self.lesson("advance")
        self.assertEqual(self.lesson("status")["state"], "finished")

    def test_demo(self):
        self.walkthrough(False)

    def test_reader(self):
        self.walkthrough(True)

    def test_invalid_revision_and_changed_input(self):
        self.begin()
        sources = self.folder / "sources"
        first, second = self.commands(self.route["steps"][0])
        self.command(*second, fail=True)
        self.assertFalse(sources.exists())
        self.command(*first)
        before = set(self.folder.rglob("*"))
        self.command(*["revision" if arg == "baseline" else arg for arg in first], fail=True)
        self.assertEqual(before, set(self.folder.rglob("*")))
        self.assertIn("новый проект", self.script("prepare", "--input", self.save(self.own_data()), fail=True))
        (self.folder / self.INPUT).write_text("{}", encoding="utf-8")
        self.command(*second, fail=True)

    def test_own_task_keeps_out_of_the_lesson(self):
        info = self.script("work", "--input", self.save(self.own_data()))
        self.assertEqual(Path(info["folder"]).resolve().parent, (self.project / "reports" / self.ID).resolve())
        self.assertFalse((self.project / "progress.sqlite3").exists())
        self.assertFalse((self.project / "practice").exists())
        self.assertIn("учебный набор", self.script("work", "--input", self.module / self.DEMO / "input.json", fail=True))

    def test_own_task_needs_a_project(self):
        data = self.module / self.DEMO / "input.json"
        self.command(f"modules/{self.ID}/scripts/work.py", "--input", data, fail=True)
        self.script("work", "--input", data, fail=True)
        self.assertFalse(self.project.exists())

    def test_section(self):
        errors, _ = build.check(ROOT)
        self.assertEqual([e for e in errors if self.ID in e], [])
        book = build.load_book(ROOT)
        entry = next(e for e in book if e["id"] == self.ID)
        self.assertEqual((entry["section"], entry["status"], entry["title"]), (self.SECTION, "open", self.route["title"]))
        self.assertEqual([e["id"] for e in topics.find_topic(book, "Начни практикум по теме " + entry["title"])], [self.ID])

    def test_no_traces_of_standalone_practicum(self):
        for path in [*self.module.rglob("*.md"), *self.module.rglob("*.py")]:
            if path.parent.name == "demo":
                continue
            text = path.read_text(encoding="utf-8")
            for old in ("results/", self.AUTHORS, "python scripts/", "TASK.md", "lesson.RESULTS"):
                self.assertNotIn(old, text, f"{path.name}: {old}")

    def test_authors_text_is_carried(self):
        if not self.inbox.is_dir():
            self.skipTest("архив автора не хранится в репозитории")
        self.assertEqual((self.module / "examples/demo/input.json").read_bytes(), (self.inbox / "examples/demo/input.json").read_bytes())
        for step in self.route["steps"]:
            ours = (self.module / step["guide"]).read_text(encoding="utf-8").replace("](../setup.md)", "](../TASK.md)")
            ours = ours.replace(f"python modules/{self.ID}/scripts/", "python scripts/").replace(" --project <папка проекта>", "")
            self.assertEqual(ours, (self.inbox / step["guide"]).read_text(encoding="utf-8"))
