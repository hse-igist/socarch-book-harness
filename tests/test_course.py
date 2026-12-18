"""Проход по темам в порядке учебника: shared/course.py."""
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from helpers import ROOT, write

import build
from shared import course, lesson


def record(section, name, status="open", **extra):
    return {"section": section, "id": name, "title": "Тема " + name, "status": status, **extra}


BOOK = [record("", "start"), record("2.1", "one"), record("2.2", "gap", "empty"), record("2.3", "two"),
        record("", "old-two", redirect="two"), record("3.1", "three"), record("Приложение 1", "extra")]


class CourseTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.modules = Path(temporary.name) / "modules"
        for name in ("one", "two", "three", "extra"):
            write(self.modules / name / "lesson.json", json.dumps({"module": name, "title": name, "steps": [
                {"id": "a", "title": "А", "guide": "a.md", "criteria": ["x"]},
                {"id": "b", "title": "Б", "guide": "b.md", "criteria": ["x"]}]}))
        self.project = Path(temporary.name) / "projects" / "проба"

    def course(self, after=None):
        return course.overview(BOOK, self.project, self.modules, after)

    def next(self, after=None):
        found = self.course(after)["next"]
        return found and found["id"]

    def begin(self, name):
        lesson.start(self.project, self.modules / name)

    def finish(self, name):
        self.begin(name)
        route = lesson.load_route(self.modules / name)
        path = lesson.practice_dir(self.project, name) / "reports" / "assessment.json"
        path.write_text(json.dumps({"learner_response": "ответ", "checks": {"x": "да"}}), encoding="utf-8")
        with closing(lesson.connect(self.project)) as db, db:
            for step in ("a", "b"):
                if lesson.complete(db, self.project, route, step, path)["state"] != "finished":
                    lesson.advance(db, route)

    def test_without_project_course_begins_with_first_topic_and_creates_nothing(self):
        found = self.course()
        self.assertEqual((found["next"]["id"], found["next"]["status"]), ("one", "open"))
        self.assertEqual([t["id"] for t in found["topics"]], ["one", "two", "three", "extra"])
        self.assertEqual((found["finished"], found["available"]), (0, 4))
        self.assertFalse(self.project.exists())

    def test_empty_folder_is_not_turned_into_a_progress_database(self):
        self.project.mkdir(parents=True)
        self.assertEqual(self.next(), "one")
        self.assertEqual(list(self.project.iterdir()), [])

    def test_empty_paragraph_is_skipped_and_named(self):
        self.finish("one")
        found = self.course("one")
        self.assertEqual(found["next"]["id"], "two")
        self.assertEqual([t["section"] for t in found["without_practicum"]], ["2.2"])

    def test_side_lesson_does_not_change_the_order(self):
        """Читатель ушёл на другую тему и просит вернуться к порядку: незаконченная тема остаётся в списке."""
        self.finish("one")
        self.begin("extra")
        found = self.course()
        self.assertEqual([t["id"] for t in found["in_progress"]], ["extra"])
        self.assertEqual(found["next"]["id"], "two")

    def test_unfinished_lesson_on_the_way_is_next(self):
        self.finish("one")
        self.begin("two")
        self.assertEqual(self.next(), "two")

    def test_skipped_topic_is_remembered(self):
        self.begin("one")
        found = course.skip(BOOK, self.project, self.modules, "one")
        self.assertEqual(found["next"]["id"], "two")
        # Пропуск действует и в новом разговоре, и после ухода на другую тему.
        self.begin("extra")
        self.assertEqual(self.next(), "two")
        found = self.course()
        self.assertEqual([t["id"] for t in found["skipped_by_reader"]], ["one"])
        self.assertEqual(course.skip(BOOK, self.project, self.modules, "one")["next"]["id"], "two")

    def test_skipped_topics_remain_available_at_the_end(self):
        self.begin("one")
        course.skip(BOOK, self.project, self.modules, "one")
        for name in ("two", "three", "extra"):
            self.finish(name)
        found = self.course()
        self.assertIsNone(found["next"])
        self.assertEqual([t["id"] for t in found["skipped_by_reader"]], ["one"])
        self.finish("one")
        self.assertEqual(self.course()["skipped_by_reader"], [])

    def test_skip_before_the_first_lesson_creates_the_project(self):
        self.assertEqual(course.skip(BOOK, self.project, self.modules, "one")["next"]["id"], "two")
        self.assertTrue((self.project / "project.md").is_file())

    def test_skip_refuses_unknown_topic_and_keeps_the_file(self):
        with self.assertRaisesRegex(lesson.LessonError, "нет темы"):
            course.skip(BOOK, self.project, self.modules, "космос")
        self.assertFalse((self.project / "course.json").exists())
        self.project.mkdir(parents=True)
        (self.project / "course.json").write_text("не json", encoding="utf-8")
        with self.assertRaisesRegex(lesson.LessonError, "course.json"):
            course.skip(BOOK, self.project, self.modules, "one")
        self.assertEqual((self.project / "course.json").read_text(encoding="utf-8"), "не json")

    def test_after_goes_forward_from_the_chosen_topic_then_returns(self):
        self.finish("three")
        self.assertEqual(self.next("three"), "extra")
        self.finish("extra")
        self.assertEqual(self.next("extra"), "one")

    def test_after_empty_paragraph(self):
        self.assertEqual(self.next("gap"), "two")

    def test_everything_finished(self):
        for name in ("one", "two", "three", "extra"):
            self.finish(name)
        found = self.course("extra")
        self.assertIsNone(found["next"])
        self.assertEqual(found["finished"], 4)

    def test_states_and_steps(self):
        self.finish("one")
        self.begin("two")
        states = {t["id"]: (t["state"], t["steps_passed"], t["steps"]) for t in self.course()["topics"]}
        self.assertEqual(states["one"], ("finished", 2, 2))
        self.assertEqual(states["two"], ("in_progress", 0, 2))
        self.assertEqual(states["three"], ("not_started", 0, 2))

    def test_topic_in_development_is_skipped_and_named(self):
        book = [dict(entry, status="development") if entry["id"] == "gap" else entry for entry in BOOK]
        found = course.overview(book, self.project, self.modules, "one")
        self.assertEqual(found["next"]["id"], "two")
        self.assertEqual([(t["id"], t["status"]) for t in found["without_practicum"]], [("gap", "development")])
        self.assertEqual(found["available"], 4)

    def test_unknown_topic_is_refused(self):
        with self.assertRaisesRegex(lesson.LessonError, "нет темы"):
            self.course("космос")

    def test_redirected_name_is_understood(self):
        self.assertEqual(self.next("old-two"), "three")


class RealCourse(unittest.TestCase):
    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", "shared/course.py", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")

    def test_chain_passes_every_available_topic_once(self):
        book = build.load_book(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            name, seen = None, []
            for _ in book:
                found = course.overview(book, Path(tmp) / "нет", ROOT / "modules", name)["next"]
                if found["id"] in seen:
                    break
                seen.append(found["id"])
                name = found["id"]
        expected = [e["id"] for e in book if not e.get("redirect") and e["status"] not in ("empty", "development") and e["id"] != "start"]
        self.assertEqual(seen, expected)

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.cli("--project", str(Path(tmp) / "projects" / "проба"))
            self.assertEqual(result.returncode, 0, result.stderr)
            # Первая тема с уроком: 2.1 и 2.2 в этой копии в разработке.
            found = json.loads(result.stdout)
            self.assertEqual(found["next"]["section"], "2.3")
            self.assertEqual([(t["section"], t["status"]) for t in found["without_practicum"]],
                             [("2.1", "development"), ("2.2", "development")])
            refused = self.cli("--project", tmp, "--after", "kosmos")
            self.assertEqual(refused.returncode, 1)
            self.assertIn("нет темы", json.loads(refused.stderr)["error"])

    def test_instructions_lead_through_the_course(self):
        for name in ("AGENTS.md", "core/lesson-protocol.md", "modules/start/setup.md"):
            self.assertIn("shared/course.py", (ROOT / name).read_text(encoding="utf-8"), name)
        self.assertIn("«Начни практикум»", (ROOT / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
