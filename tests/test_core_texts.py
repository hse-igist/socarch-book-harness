import unittest

from helpers import ROOT

import build

PHRASES = ("Начни практикум по теме", "Продолжим")
MODES = ("«Объясни»", "«Моя задача»", "«Проверь»")
READER_FILES = ["AGENTS.md", "README.md", "START.md", "FAQ.md", "core/persona.md", "core/protocol.md", "core/lesson-protocol.md",
                "core/safety.md", "core/project-layout.md", "modules/start/module.md", "modules/start/setup.md",
                "modules/api-open-data/module.md", "modules/api-open-data/lessons/source.md",
                "modules/api-open-data/lessons/queries.md", "modules/api-open-data/lessons/brief.md"]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


class CoreTextsTest(unittest.TestCase):
    def test_entry_phrases(self):
        for name in ("AGENTS.md", "README.md", "core/protocol.md"):
            for phrase in PHRASES:
                self.assertIn(phrase, read(name), f"{name}: {phrase}")

    def test_modes_in_protocol(self):
        for mode in MODES:
            self.assertIn(mode, read("core/protocol.md"))

    def test_old_modes_are_gone(self):
        text = read("core/protocol.md") + read("AGENTS.md") + read("README.md")
        for old in ("«покажи»", "«задание»", "«по шагам»", "Раздел start", "demo-"):
            self.assertNotIn(old, text, old)

    def test_roles(self):
        for role in ("исполнитель", "ассистент", "противопоказан"):
            self.assertIn(role, read("core/protocol.md"))

    def test_lesson_only_section_behaviour_is_described(self):
        text = read("core/protocol.md")
        self.assertIn("только урок", text)
        self.assertIn("отдельной справки", text)

    def test_agents_md_routes_by_topic(self):
        text = read("AGENTS.md")
        for needle in ("book.yaml", "shared/topics.py", "shared/lesson.py", "overview", "practice/", "core/lesson-protocol.md",
                       "core/protocol.md", "projects/", "внешняя модель", "py -3", "`development`", "в разработке"):
            self.assertIn(needle, text, needle)

    def test_lesson_protocol(self):
        text = read("core/lesson-protocol.md")
        for needle in ("assessment-", "complete", "advance", "не считаются ответом", "baseline", "revision",
                       "learner_response", "checks", "снимок", "start"):
            self.assertIn(needle, text, needle)

    def test_lesson_opening_and_closing_are_described(self):
        text = read("core/lesson-protocol.md")
        for needle in ("Вступление к новому уроку", "оценок нет", "«Продолжим»", "`finished` и `available`", "что ученик теперь умеет",
                       "lesson-summary.md", "дословно"):
            self.assertIn(needle, text, needle)

    def test_help_goes_by_steps_and_never_gives_the_answer(self):
        text = read("core/lesson-protocol.md").split("## Если ученик затрудняется", 1)[1].split("\n## ", 1)[0]
        order = [text.index(word) for word in ("**Проще.**", "**Где смотреть.**", "**Похожий пример.**", "**Остановка.**")]
        self.assertEqual(order, sorted(order))
        self.assertIn("Не бери для примера данные, категории и числа урока", text)
        self.assertIn("запрет действует на всех ступенях", text)

    def test_faq_is_reachable_and_matches_the_programs(self):
        for name in ("README.md", "START.md", "core/protocol.md"):
            self.assertIn("FAQ.md", read(name), name)
        text = read("FAQ.md")
        self.assertGreaterEqual(len([line for line in text.splitlines() if line.startswith("**") and line.endswith("?**")]), 12)
        for phrase in ("«Не понимаю»", "«Собери итог урока»", "«Продолжим»", "«Моя задача»", "«Пропустим эту тему»"):
            self.assertIn(phrase, text, phrase)
            self.assertIn(phrase, read("README.md"), phrase)
        self.assertIn("в новом проекте", text)  # движок не открывает пройденный урок повторно

    def test_example_talk_is_not_taken_from_lessons(self):
        for path in (ROOT / "modules").rglob("*"):
            if path.is_file() and path.suffix in (".md", ".csv", ".json"):
                self.assertNotIn("причал", path.read_text(encoding="utf-8").lower(), str(path))

    def test_project_layout_has_practice_and_source_passport(self):
        text = read("core/project-layout.md")
        for needle in ("`practice/`", "`progress.sqlite3`", "Паспорт источника", "raw_sha256", "table_sha256",
                       "requested_url", "retrieved_at_utc", "mode", "не смешивается"):
            self.assertIn(needle, text, needle)
        layout = build.load_layout(ROOT)
        self.assertIn("practice/", layout)
        self.assertIn("progress.sqlite3", layout)

    def test_no_chat_path_left(self):
        for name in READER_FILES:
            text = read(name)
            for old in ("chat/", "setup-chat", "«Начнём»", "файл для чата", "вставьте в диалог"):
                self.assertNotIn(old, text, f"{name}: {old}")

    def test_commands_do_not_depend_on_operating_system(self):
        for name in READER_FILES:
            text = read(name)
            for bad in ("python3 ", "cp -R", "rm -", "```powershell", "```bash"):
                self.assertNotIn(bad, text, f"{name}: {bad}")

    def test_claude_md_points_to_agents(self):
        self.assertEqual(read("CLAUDE.md").strip(), "@AGENTS.md")

    def test_principles_hold_the_manifesto_rules(self):
        text = read("core/principles.md")
        self.assertNotIn("TODO", text)
        rules = text.split("## Положения манифеста")[1].split("## Кентаврическая модель")[0]
        for thesis in ("2.2", "2.3", "3.1", "3.2", "3.3", "3.4", "3.5"):
            self.assertIn(f"(тезис {thesis})", rules, thesis)
        for needle in ("раскрыта", "проверен", "принята", "предварительным", "не нейтрален"):
            self.assertIn(needle, rules, needle)
        model = text.split("## Кентаврическая модель")[1].split("## Источники")[0]
        for needle in ("ответственность за результат несёт человек", "§ 3.10", "§ 4.7", "исполнитель, ассистент, противопоказан"):
            self.assertIn(needle, model, needle)
        sources = text.split("## Источники")[1]
        for needle in ("10.31992/0869-3617-2026-35-8-9-12-20", "Creative Commons Attribution 4.0", "под ред. С. В. Володенкова"):
            self.assertIn(needle, sources, needle)

    def test_section_4_3_names_its_author(self):
        entry = next(e for e in build.load_book(ROOT) if e["id"] == "stakeholder-analysis")
        self.assertEqual(entry["authors"], "Д. И. Земцов")
        self.assertIn('authors: "Д. И. Земцов"', read("modules/stakeholder-analysis/module.md"))

    def test_env_example_has_three_keys(self):
        text = read(".env.example")
        for key in ("LLM_BASE_URL=", "LLM_API_KEY=", "LLM_MODEL="):
            self.assertIn(key, text)

    def test_agent_is_named_as_external_model(self):
        for name in ("core/safety.md", "AGENTS.md", "README.md", "modules/start/setup.md"):
            self.assertIn("внешняя модель", read(name), name)

    def test_repo_passes_check(self):
        self.assertEqual(build.check(ROOT)[0], [])

    def test_reader_never_hears_about_drafts(self):
        """Решение редактора: разделы не называются черновиками, помощник об этом не предупреждает."""
        self.assertNotIn("draft", read("AGENTS.md") + read("book.yaml"))
        for name in ("AGENTS.md", "README.md", "START.md", "core/protocol.md", "core/lesson-protocol.md"):
            self.assertNotIn("черновик", read(name).lower(), name)
            self.assertNotIn("не прошёл проверку", read(name), name)

    def test_copy_for_students_has_no_editor_materials(self):
        for name in ("templates", "docs", "inbox", "from-other"):
            self.assertFalse((ROOT / name).exists(), name)
        for name in ("AGENTS.md", "README.md", "START.md", "FAQ.md"):
            for word in ("templates/", "inbox/", "INTAKE", "Режим редактора"):
                self.assertNotIn(word, read(name), f"{name}: {word}")

    def test_readme_names_what_is_open_and_what_is_in_development(self):
        book = [e for e in build.load_book(ROOT) if not e.get("redirect")]
        text = read("README.md")
        table = text.split("<!-- sections:start -->")[1].split("<!-- sections:end -->")[0]
        labels = {"open": "доступен", "development": "в разработке", "empty": "практикума нет"}
        for entry in book:
            section = entry["section"] or "служебный"
            self.assertIn(f"| {section} | {entry['title']} | {entry['id']} | {labels[entry['status']]} |", table)
            self.assertEqual((ROOT / "modules" / entry["id"]).is_dir(), entry["status"] == "open", entry["id"])
        opened = [e for e in book if e["status"] == "open" and e["id"] != "start"]
        self.assertEqual([e["section"] for e in opened], ["2.3", "4.3"])
        now = text.split("## Что можно пройти сейчас")[1].split("## Как начать")[0]
        for entry in opened:
            self.assertIn(f"| {entry['section']} | {entry['title']} |", now)
        for label in ("**доступен**", "**в разработке**", "**практикума нет**"):
            self.assertIn(label, text)

    def test_start_module_is_open(self):
        entry = next(e for e in build.load_book(ROOT) if e["id"] == "start")
        self.assertEqual(entry["status"], "open")
        self.assertEqual(entry["title"], "Первый запуск")

    def test_no_leftovers_in_reader_facing_files_of_section_3_1(self):
        base = ROOT / "modules" / "ai-text-coding"
        if not base.is_dir():
            self.skipTest("раздел 3.1 в этой копии в разработке")
        files = [base / "module.md", base / "methods.md", base / "setup.md"] + sorted((base / "forms").glob("*.md")) + sorted((base / "lessons").glob("*.md"))
        for path in files:
            text = path.read_text(encoding="utf-8")
            for bad in ("python3 ", "cp -R", "в чате", "/ чат", "chat"):
                self.assertNotIn(bad, text, f"{path.name}: {bad}")

    def test_program_help_does_not_name_python3(self):
        scripts = sorted((ROOT / "modules").glob("*/scripts/*.py")) + sorted((ROOT / "shared").glob("*.py")) + sorted((ROOT / "tools").glob("*.py"))
        for path in scripts:
            self.assertNotIn("python3 ", path.read_text(encoding="utf-8"), path.name)

    def test_programs_print_utf8_whatever_the_console_encoding(self):
        import os
        import subprocess
        import sys
        env = dict(os.environ, PYTHONIOENCODING="cp1252")
        example = ROOT / "modules/ai-text-coding/examples/saturday-classes"
        commands = [
            ["modules/ai-text-coding/scripts/codebook.py", "check", str(example / "codebook/codebook-v1.md")],
            ["modules/ai-text-coding/scripts/quotes.py", "--project", str(example), "--texts", "gold/sample.csv", "--run", "demo-1"],
            ["modules/ai-text-coding/scripts/agreement.py", "--project", str(example), "--experts", "gold/expert-a.csv", "gold/expert-b.csv", "--runs", "demo-2"],
            ["tools/build.py", "check"],
            ["shared/topics.py", "--list"],
        ]
        commands = [command for command in commands if (ROOT / command[0]).is_file()]
        self.assertGreaterEqual(len(commands), 2)
        for command in commands:
            result = subprocess.run([sys.executable] + command, cwd=ROOT, env=env, capture_output=True)
            self.assertNotIn(b"UnicodeEncodeError", result.stderr, command[0])
            result.stdout.decode("utf-8")
            self.assertRegex(result.stdout.decode("utf-8"), "[а-яА-Я]", command[0])


if __name__ == "__main__":
    unittest.main()
