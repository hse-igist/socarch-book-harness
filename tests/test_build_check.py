import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from helpers import edit, make_repo, read, write

import build

OTHER = '- section: "9.8"\n  id: other\n  title: Другой\n  authors: ""\n  status: %s\n'


def quiet_main(argv, root):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = build.main(argv, root=root)
    return code, out.getvalue()


class BuildCheckTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(self._tmp.name))
        self.module = self.repo / "modules/demo/module.md"
        self.book = self.repo / "book.yaml"

    def errors(self):
        return build.check(self.repo)[0]

    def assert_error(self, fragment):
        errs = self.errors()
        self.assertTrue(any(fragment in e for e in errs), f"нет ошибки с «{fragment}»: {errs}")

    def test_valid_repo_has_no_errors(self):
        self.assertEqual(build.check(self.repo), ([], []))

    def test_duplicate_id(self):
        write(self.book, read(self.book) * 2)
        self.assert_error("повторяется")

    def test_bad_id(self):
        edit(self.book, "id: demo", "id: Demo_1")
        self.assert_error("недопустимое имя")

    def test_unknown_status(self):
        edit(self.book, "status: open", "status: done")
        self.assert_error("неизвестный статус")

    def test_old_status_is_rejected(self):
        edit(self.book, "status: open", "status: chat-tested")
        self.assert_error("неизвестный статус")

    def test_tested_status_is_accepted(self):
        edit(self.book, "status: open", "status: tested")
        self.assertEqual(self.errors(), [])

    def test_module_missing_in_book(self):
        write(self.repo / "modules/x/module.md", read(self.module).replace("id: demo", "id: x"))
        self.assert_error("нет в book.yaml")

    def test_open_without_folder(self):
        write(self.book, read(self.book) + OTHER % "open")
        self.assert_error("нет папки раздела")

    def test_empty_status_needs_no_folder(self):
        write(self.book, read(self.book) + OTHER % "empty")
        self.assertEqual(self.errors(), [])

    def test_unfinished_folder_with_empty_status_is_warning(self):
        write(self.book, read(self.book) + OTHER % "empty")
        write(self.repo / "modules/other/scripts/tool.py", "print(1)\n")
        errors, warnings = build.check(self.repo)
        self.assertEqual(errors, [])
        self.assertTrue(any("modules/other" in w and "module.md" in w for w in warnings))

    def test_folder_without_module_md_and_open_status_is_error(self):
        self.module.unlink()
        self.assert_error("нет module.md")

    def test_frontmatter_id_mismatch(self):
        edit(self.module, "id: demo", "id: other")
        self.assert_error("не совпадает с папкой")

    def test_missing_field(self):
        edit(self.module, "summary: Раздел для тестов\n", "")
        self.assert_error("нет поля summary")

    def test_bad_tool_access(self):
        edit(self.module, "tool_access: procedure", "tool_access: maybe")
        self.assert_error("недопустимое значение tool_access")

    def test_missing_required_heading(self):
        edit(self.module, "## Указания помощнику\n", "")
        self.assert_error("нет части «Указания помощнику»")

    def test_only_two_headings_are_required(self):
        write(self.module, read(self.module).split("## Что получится")[0]
              + "## Что получится\n\nТекст.\n\n## Указания помощнику\n\nТекст.\n")
        (self.repo / "modules/demo/setup.md").unlink()
        self.assertEqual(self.errors(), [])

    def test_unknown_required_module(self):
        edit(self.module, "requires: []", "requires: [nope]")
        self.assert_error("неизвестный раздел nope")

    def test_unknown_project_folder(self):
        edit(self.module, "writes: [reports/, logs/]", "writes: [models/]")
        self.assert_error("нет в project-layout.md")

    def test_redirect_to_unknown(self):
        write(self.book, read(self.book) + '- section: ""\n  id: old-name\n  title: Старое имя\n  authors: ""\n  status: empty\n  redirect: nope\n')
        self.assert_error("переадресация на неизвестный раздел")

    def test_redirect_to_known_is_fine(self):
        write(self.book, read(self.book) + '- section: ""\n  id: old-name\n  title: Старое имя\n  authors: ""\n  status: empty\n  redirect: demo\n')
        self.assertEqual(self.errors(), [])

    def test_todo_with_ready_is_error(self):
        edit(self.book, "status: open", "status: ready")
        write(self.module, read(self.module) + "\nTODO(автор): уточнить\n")
        self.assert_error("TODO при статусе ready")

    def test_todo_with_open_is_warning(self):
        write(self.module, read(self.module) + "\nTODO(автор): уточнить\n")
        errors, warnings = build.check(self.repo)
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("TODO", warnings[0])

    def test_broken_frontmatter_is_reported_not_raised(self):
        write(self.module, "# Без шапки\n")
        self.assert_error("нет шапки")

    def test_main_check_exit_codes(self):
        self.assertEqual(quiet_main(["check"], self.repo)[0], 0)
        edit(self.book, "status: open", "status: done")
        code, out = quiet_main(["check"], self.repo)
        self.assertEqual(code, 1)
        self.assertIn("неизвестный статус", out)

    def test_development_status_needs_no_folder_and_has_a_label(self):
        write(self.book, read(self.book) + OTHER % "development")
        self.assertEqual(quiet_main(["build"], self.repo)[0], 0)
        self.assertIn("| 9.8 | Другой | other | в разработке |", read(self.repo / "README.md"))

    def test_build_writes_topics_table(self):
        write(self.book, read(self.book) + OTHER % "empty")
        self.assertEqual(quiet_main(["build"], self.repo)[0], 0)
        readme = read(self.repo / "README.md")
        table = readme.split("<!-- sections:start -->")[1].split("<!-- sections:end -->")[0]
        self.assertIn("| Параграф | Тема | Раздел | Статус |", table)
        self.assertIn("| 9.9 | Учебный раздел | demo | доступен |", table)
        self.assertIn("| 9.8 | Другой | other | практикума нет |", table)
        self.assertFalse((self.repo / "chat").exists())

    def test_build_is_repeatable(self):
        quiet_main(["build"], self.repo)
        first = read(self.repo / "README.md")
        quiet_main(["build"], self.repo)
        self.assertEqual(read(self.repo / "README.md"), first)

    def test_build_refuses_on_errors(self):
        edit(self.book, "status: open", "status: done")
        before = read(self.repo / "README.md")
        self.assertEqual(quiet_main(["build"], self.repo)[0], 1)
        self.assertEqual(read(self.repo / "README.md"), before)

    def test_readme_without_markers_is_an_error(self):
        write(self.repo / "README.md", "# Практикум\n")
        self.assertEqual(quiet_main(["build"], self.repo)[0], 1)


class LessonCheckTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(self._tmp.name))
        self.dir = self.repo / "modules/demo"
        self.route = {"module": "demo", "title": "Урок", "seed": "examples/set", "steps": [
            {"id": "a", "title": "Шаг", "guide": "lessons/a.md", "dataset": "d", "criteria": ["x", "y"]}]}
        write(self.dir / "lessons/a.md", "Вопрос ученику.\n\n- `x` — первое.\n- `y` — второе.\n")
        write(self.dir / "examples/set/file.csv", "id\n")
        write(self.dir / "snapshots/s.json", "{}")
        write(self.dir / "snapshots/manifest.json", json.dumps({"d": {"file": "s.json", "retrieved_at_utc": "2026-11-26T10:00:00Z", "url": "https://x"}}))
        self.save()

    def save(self):
        write(self.dir / "lesson.json", json.dumps(self.route, ensure_ascii=False))

    def assert_error(self, fragment):
        errs = build.check(self.repo)[0]
        self.assertTrue(any(fragment in e for e in errs), f"нет ошибки с «{fragment}»: {errs}")

    def test_valid_lesson(self):
        self.assertEqual(build.check(self.repo)[0], [])

    def test_missing_card(self):
        (self.dir / "lessons/a.md").unlink()
        self.assert_error("нет карточки lessons/a.md")

    def test_criterion_missing_in_card(self):
        write(self.dir / "lessons/a.md", "Вопрос.\n\n- `x` — первое.\n")
        self.assert_error("в карточке lessons/a.md нет критерия y")

    def test_step_without_criteria(self):
        self.route["steps"][0]["criteria"] = []
        self.save()
        self.assert_error("у шага a нет критериев")

    def test_missing_snapshot_file(self):
        (self.dir / "snapshots/s.json").unlink()
        self.assert_error("нет файла снимка s.json")

    def test_missing_seed(self):
        self.route["seed"] = "examples/none"
        self.save()
        self.assert_error("нет папки seed examples/none")

    def test_broken_lesson_json(self):
        write(self.dir / "lesson.json", "{не json")
        self.assert_error("lesson.json")

    def test_snapshot_file_not_in_manifest(self):
        write(self.dir / "snapshots/extra.json", "{}")
        self.assert_error("снимок extra.json не перечислен в manifest.json")

    def test_dataset_steps_need_manifest(self):
        self.route.pop("seed")
        self.save()
        (self.dir / "snapshots/manifest.json").unlink()
        (self.dir / "snapshots/s.json").unlink()
        self.assert_error("нет snapshots/manifest.json")

    def test_teaching_set_lesson_needs_no_manifest(self):
        (self.dir / "snapshots/manifest.json").unlink()
        (self.dir / "snapshots/s.json").unlink()
        self.assertEqual(build.check(self.repo)[0], [])
        self.route.pop("seed")
        self.save()
        self.assert_error("нет snapshots/manifest.json")

    def test_lesson_module_must_match_folder(self):
        self.route["module"] = "imya-razdela"
        self.save()
        self.assert_error("module «imya-razdela» не совпадает с папкой «demo»")

    def test_step_without_id(self):
        del self.route["steps"][0]["id"]
        self.save()
        self.assert_error("у шага нет кода")

    def test_step_that_is_not_an_object(self):
        self.route["steps"] = ["строка"]
        self.save()
        self.assert_error("lesson.json")

    def test_cards_without_route(self):
        (self.dir / "lesson.json").unlink()
        self.assert_error("есть папка lessons, но нет lesson.json")

    def test_duplicate_step_ids(self):
        self.route["steps"].append(dict(self.route["steps"][0]))
        self.save()
        self.assert_error("шаг a повторяется")


if __name__ == "__main__":
    unittest.main()
