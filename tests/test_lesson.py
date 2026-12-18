import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from helpers import ROOT, write

from shared import lesson
from shared.lesson import LessonError

ROUTE = {"module": "demo", "title": "Учебный урок", "steps": [
    {"id": "a", "title": "Шаг с данными", "guide": "lessons/a.md", "dataset": "numbers", "criteria": ["x", "y"]},
    {"id": "b", "title": "Шаг без данных", "guide": "lessons/b.md", "criteria": ["z"]},
]}


class LessonTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.project = self.tmp / "projects" / "мой проект"
        self.project.mkdir(parents=True)
        self.module_dir = self.make_module("demo", ROUTE)
        self.route = lesson.load_route(self.module_dir)
        self.db = lesson.connect(self.project)
        self.addCleanup(self.db.close)
        self.practice = lesson.practice_dir(self.project, "demo")

    def make_module(self, name, route, seed=False):
        module_dir = self.tmp / "modules" / name
        data = dict(route, module=name)
        if seed:
            data["seed"] = "examples/set"
            write(module_dir / "examples/set/corpus/texts.csv", "id,text\n1,т\n")
        write(module_dir / "lesson.json", json.dumps(data, ensure_ascii=False))
        return module_dir

    def run_file(self, name, text="данные"):
        path = self.practice / "sources" / name
        write(path, text)
        return path

    def register(self, slot, params, mode="snapshot", name=None, route=None, project=None):
        path = self.run_file(name or f"{slot}.csv")
        return lesson.register_run(self.db, project or self.project, route or self.route, "a", slot, params, {"table": path}, mode)

    def assessment(self, step, checks, response="мой ответ", inside=True):
        folder = self.practice / "reports" if inside else self.tmp
        path = folder / f"assessment-{step}.json"
        write(path, json.dumps({"learner_response": response, "checks": checks}, ensure_ascii=False))
        return path

    def pass_step_a(self):
        self.register("baseline", {"n": 1, "m": 1})
        self.register("revision", {"n": 2, "m": 1})
        return lesson.complete(self.db, self.project, self.route, "a", self.assessment("a", {"x": "сказал x", "y": "сказал y"}))

    def test_status_of_new_lesson_is_first_step_in_progress(self):
        s = lesson.status(self.db, self.route)
        self.assertEqual((s["state"], s["current"]["id"], s["next"]["id"]), ("in_progress", "a", "b"))
        self.assertEqual(s["module"], "demo")
        self.assertEqual(set(s["next"]), {"id", "title"})
        self.assertEqual(s["current"]["criteria"], ["x", "y"])

    def test_start_creates_practice_dir_and_copies_seed_once(self):
        module_dir = self.make_module("seeded", ROUTE, seed=True)
        s = lesson.start(self.project, module_dir)
        target = lesson.practice_dir(self.project, "seeded") / "corpus/texts.csv"
        self.assertEqual(target.read_text(encoding="utf-8"), "id,text\n1,т\n")
        self.assertEqual(s["state"], "in_progress")
        self.assertTrue((lesson.practice_dir(self.project, "seeded") / "reports").is_dir())
        target.write_text("изменено читателем", encoding="utf-8")
        lesson.start(self.project, module_dir)
        self.assertEqual(target.read_text(encoding="utf-8"), "изменено читателем")

    def test_start_creates_missing_project_with_passport(self):
        new_project = self.tmp / "projects" / "novyj"
        s = lesson.start(new_project, self.module_dir)
        self.assertEqual(s["state"], "in_progress")
        passport = (new_project / "project.md").read_text(encoding="utf-8")
        for heading in ("# Проект: novyj", "## Вопрос", "## Текущий шаг"):
            self.assertIn(heading, passport)
        (new_project / "project.md").write_text("заполнено читателем", encoding="utf-8")
        lesson.start(new_project, self.module_dir)
        self.assertEqual((new_project / "project.md").read_text(encoding="utf-8"), "заполнено читателем")

    def test_practice_dir_passed_as_project_is_refused(self):
        lesson.start(self.project, self.module_dir)
        with self.assertRaises(LessonError) as c:
            lesson.connect(self.practice)
        self.assertIn("папку проекта", str(c.exception))
        self.assertFalse((self.practice / "progress.sqlite3").exists())

    def test_seed_readme_is_not_copied_to_learner(self):
        module_dir = self.make_module("seeded", ROUTE, seed=True)
        write(module_dir / "examples/set/README.md", "ответы к уроку")
        lesson.start(self.project, module_dir)
        folder = lesson.practice_dir(self.project, "seeded")
        self.assertFalse((folder / "README.md").exists())
        self.assertTrue((folder / "corpus/texts.csv").is_file())

    def test_interrupted_start_copies_seed_again(self):
        module_dir = self.make_module("seeded", ROUTE, seed=True)
        (lesson.practice_dir(self.project, "seeded") / "reports").mkdir(parents=True)
        lesson.start(self.project, module_dir)
        self.assertTrue((lesson.practice_dir(self.project, "seeded") / "corpus/texts.csv").is_file())

    def test_route_with_broken_step_is_a_clear_error(self):
        for steps in ([{"title": "без кода", "guide": "a.md", "criteria": ["x"]}],
                      [{"id": "a", "title": "без критериев", "guide": "a.md"}], ["не объект"]):
            module_dir = self.make_module("broken", {"module": "broken", "steps": steps})
            with self.assertRaises(LessonError):
                lesson.load_route(module_dir)

    def test_only_current_step_can_be_worked(self):
        with self.assertRaises(LessonError) as c:
            lesson.register_run(self.db, self.project, self.route, "b", "baseline", {"n": 1}, {}, "snapshot")
        self.assertIn("Сначала завершите текущий шаг a", str(c.exception))

    def test_unknown_step(self):
        with self.assertRaises(LessonError):
            lesson.complete(self.db, self.project, self.route, "нет", self.assessment("a", {}))

    def test_revision_needs_baseline(self):
        with self.assertRaises(LessonError) as c:
            self.register("revision", {"n": 1})
        self.assertIn("baseline", str(c.exception))

    def test_revision_must_change_exactly_one_parameter(self):
        self.register("baseline", {"n": 1, "m": 1})
        for params in ({"n": 1, "m": 1}, {"n": 2, "m": 2}):
            with self.assertRaises(LessonError) as c:
                self.register("revision", params)
            self.assertIn("ровно один параметр", str(c.exception))
        self.register("revision", {"n": 2, "m": 1})

    def test_check_run_validates_without_registering(self):
        lesson.check_run(self.db, self.route, "a", "baseline", {"n": 1}, "snapshot")
        self.assertEqual(lesson.status(self.db, self.route)["runs"], {})
        with self.assertRaises(LessonError):
            lesson.check_run(self.db, self.route, "a", "revision", {"n": 1}, "snapshot")
        self.register("baseline", {"n": 1, "m": 1})
        with self.assertRaises(LessonError):
            lesson.check_run(self.db, self.route, "a", "revision", {"n": 2, "m": 2}, "snapshot")
        with self.assertRaises(LessonError):
            lesson.check_run(self.db, self.route, "a", "revision", {"n": 2, "m": 1}, "live")
        lesson.check_run(self.db, self.route, "a", "revision", {"n": 2, "m": 1}, "snapshot")
        lesson.check_run(self.db, self.route, "a", "revision", {"n": 2, "m": 1}, None)

    def test_revision_must_use_same_mode(self):
        self.register("baseline", {"n": 1}, mode="snapshot")
        with self.assertRaises(LessonError) as c:
            self.register("revision", {"n": 2}, mode="live")
        self.assertIn("в одном режиме", str(c.exception))

    def test_new_baseline_drops_revision(self):
        self.register("baseline", {"n": 1})
        self.register("revision", {"n": 2})
        self.register("baseline", {"n": 5}, name="baseline2.csv")
        self.assertEqual(set(lesson.status(self.db, self.route)["runs"]), {"baseline"})

    def test_run_record_keeps_relative_paths_and_hashes(self):
        record = self.register("baseline", {"n": 1})
        self.assertEqual(record["files"], {"table": "sources/baseline.csv"})
        self.assertEqual(len(record["sha256"]["table"]), 64)

    def test_run_file_outside_practice_dir_is_refused(self):
        outside = self.tmp / "чужой.csv"
        write(outside, "x")
        with self.assertRaises(LessonError):
            lesson.register_run(self.db, self.project, self.route, "a", "baseline", {"n": 1}, {"table": outside}, "snapshot")

    def test_complete_needs_both_slots(self):
        self.register("baseline", {"n": 1})
        with self.assertRaises(LessonError) as c:
            lesson.complete(self.db, self.project, self.route, "a", self.assessment("a", {"x": "1", "y": "2"}))
        self.assertIn("исходный и повторный", str(c.exception))

    def test_complete_detects_changed_file(self):
        self.register("baseline", {"n": 1})
        self.register("revision", {"n": 2})
        (self.practice / "sources/baseline.csv").write_text("подправлено", encoding="utf-8")
        with self.assertRaises(LessonError) as c:
            lesson.complete(self.db, self.project, self.route, "a", self.assessment("a", {"x": "1", "y": "2"}))
        self.assertIn("изменён или отсутствует: sources/baseline.csv", str(c.exception))

    def test_complete_needs_evidence_for_every_criterion(self):
        self.register("baseline", {"n": 1})
        self.register("revision", {"n": 2})
        for checks in ({"x": "1"}, {"x": "", "y": "2"}, {"x": "1", "y": "2", "лишний": "3"}):
            with self.assertRaises(LessonError):
                lesson.complete(self.db, self.project, self.route, "a", self.assessment("a", checks))
        with self.assertRaises(LessonError):
            lesson.complete(self.db, self.project, self.route, "a", self.assessment("a", {"x": "1", "y": "2"}, response="  "))

    def test_assessment_must_be_inside_practice_dir(self):
        self.register("baseline", {"n": 1})
        self.register("revision", {"n": 2})
        with self.assertRaises(LessonError) as c:
            lesson.complete(self.db, self.project, self.route, "a", self.assessment("a", {"x": "1", "y": "2"}, inside=False))
        self.assertIn("practice/demo", str(c.exception))

    def test_complete_then_advance_then_finished(self):
        s = self.pass_step_a()
        self.assertEqual((s["state"], s["current"]["id"]), ("awaiting_advance", "a"))
        s = lesson.advance(self.db, self.route)
        self.assertEqual((s["state"], s["current"]["id"]), ("in_progress", "b"))
        s = lesson.complete(self.db, self.project, self.route, "b", self.assessment("b", {"z": "сказал z"}))
        self.assertEqual(s["state"], "finished")
        self.assertEqual(len(s["completed"]), 2)

    def test_advance_after_finish_says_lesson_is_done(self):
        self.pass_step_a()
        lesson.advance(self.db, self.route)
        lesson.complete(self.db, self.project, self.route, "b", self.assessment("b", {"z": "сказал z"}))
        with self.assertRaises(LessonError) as c:
            lesson.advance(self.db, self.route)
        self.assertIn("Урок уже пройден", str(c.exception))

    def test_advance_before_complete_is_refused(self):
        with self.assertRaises(LessonError):
            lesson.advance(self.db, self.route)

    def test_work_is_refused_while_awaiting_advance(self):
        self.pass_step_a()
        with self.assertRaises(LessonError):
            self.register("baseline", {"n": 9}, name="again.csv")

    def test_progress_is_separate_per_module(self):
        self.pass_step_a()
        other = lesson.load_route(self.make_module("other", ROUTE))
        self.assertEqual(lesson.status(self.db, other)["state"], "in_progress")
        self.assertEqual(lesson.status(self.db, other)["current"]["id"], "a")
        self.assertEqual(lesson.status(self.db, other)["runs"], {})

    def test_progress_is_separate_per_project(self):
        self.pass_step_a()
        second = self.tmp / "projects" / "второй"
        second.mkdir()
        with closing(lesson.connect(second)) as db2:
            self.assertEqual(lesson.status(db2, self.route)["state"], "in_progress")
        self.assertFalse((second / "practice").exists())

    def test_overview_lists_only_started_lessons(self):
        self.make_module("other", ROUTE)
        self.assertEqual(lesson.overview(self.project, self.tmp / "modules"), [])
        lesson.start(self.project, self.module_dir)
        items = lesson.overview(self.project, self.tmp / "modules")
        self.assertEqual([(i["module"], i["state"], i["current"]) for i in items], [("demo", "in_progress", "a")])

    def test_cli_prints_json_and_error_without_traceback(self):
        script = str(ROOT / "shared" / "lesson.py")
        base = [sys.executable, script, "--project", str(self.project), "--module-dir", str(self.module_dir)]
        ok = subprocess.run(base + ["status"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["current"]["id"], "a")
        bad = subprocess.run(base + ["advance"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("error", json.loads(bad.stderr))
        self.assertNotIn("Traceback", bad.stderr)

    def test_locked_database_message_is_in_russian(self):
        self.assertIn("другая команда", lesson.explain(lesson.sqlite3.OperationalError("database is locked")))
        self.assertEqual(lesson.explain(LessonError("текст")), "текст")


if __name__ == "__main__":
    unittest.main()
