import json
import unittest

from helpers import ROOT

import build
from shared.topics import available_topics, find_topic

BOOK = [
    {"section": "2.3", "id": "api-open-data", "title": "API и порталы открытых данных"},
    {"section": "2.2", "id": "public-data-archives", "title": "Публичные архивы первичных данных"},
    {"section": "2.1", "id": "open-secondary-sources", "title": "Открытые источники вторичных данных"},
    {"section": "3.5", "id": "ontograph", "title": "Онтограф"},
    {"section": "", "id": "old-name", "title": "Старое", "redirect": "ontograph"},
]


def ids(query):
    return [e["id"] for e in find_topic(BOOK, query)]


class TopicsTest(unittest.TestCase):
    def test_exact_title(self):
        self.assertEqual(ids("API и порталы открытых данных"), ["api-open-data"])

    def test_case_and_phrase(self):
        self.assertEqual(ids('Начни практикум по теме «api и  порталы открытых данных».'), ["api-open-data"])

    def test_partial(self):
        self.assertEqual(ids("порталы открытых данных"), ["api-open-data"])

    def test_title_inside_longer_query(self):
        self.assertEqual(ids("практикум по теме онтограф, пожалуйста"), ["ontograph"])

    def test_ambiguous(self):
        self.assertEqual(sorted(ids("данных")), ["api-open-data", "open-secondary-sources", "public-data-archives"])

    def test_by_section_and_id(self):
        self.assertEqual(ids("2.3"), ["api-open-data"])
        self.assertEqual(ids("Раздел 2.3"), ["api-open-data"])
        self.assertEqual(ids("api-open-data"), ["api-open-data"])

    def test_redirect_leads_to_target_topic(self):
        found = find_topic(BOOK, "Начни практикум по теме Старое")
        self.assertEqual([e["id"] for e in found], ["ontograph"])
        self.assertEqual(found[0]["redirected_from"], "Старое")
        self.assertEqual([e["id"] for e in find_topic(BOOK, "old-name")], ["ontograph"])

    def test_empty_query_returns_nothing(self):
        self.assertEqual(ids("начни практикум по теме"), [])

    def test_matches_whole_words_only(self):
        book = BOOK + [{"section": "3.1", "id": "ai-text-coding", "title": "ИИ в классических методах анализа текстов"},
                       {"section": "3.6", "id": "heritage-atlas", "title": "Атлас наследия России"}]
        self.assertEqual([e["id"] for e in find_topic(book, "ИИ")], ["ai-text-coding"])
        self.assertEqual([e["id"] for e in find_topic(book, "порталы открытых")], ["api-open-data"])

    def test_id_inside_phrase(self):
        self.assertEqual(ids("Начни практикум по теме api-open-data"), ["api-open-data"])

    def test_nothing(self):
        self.assertEqual(ids("космос"), [])

    def test_available_topics_skip_topics_in_development(self):
        book = [dict(BOOK[0], status="open"), dict(BOOK[1], status="development")]
        self.assertEqual([e["id"] for e in available_topics(book)], [BOOK[0]["id"]])
        self.assertEqual(find_topic(book, str(BOOK[1]["title"]))[0]["status"], "development")

    def test_available_topics_skip_empty_and_redirects(self):
        book = [dict(BOOK[0], status="open"), dict(BOOK[1], status="empty"), dict(BOOK[3], status="ready"),
                dict(BOOK[4], status="open")]
        self.assertEqual([e["id"] for e in available_topics(book)], ["api-open-data", "ontograph"])


class BookTest(unittest.TestCase):
    """Действующее оглавление: номера, приложения и прежние названия тем."""

    def setUp(self):
        self.book = build.load_book(ROOT)

    def found(self, query):
        return [e["id"] for e in find_topic(self.book, query)]

    def test_numbers_and_appendices(self):
        for query, expected in (("2.1", "public-data-archives"), ("2.2", "open-secondary-sources"), ("3.7", "community-analytics"),
                                ("4.6", "forecasting"), ("Приложение 1", "career-trajectories"),
                                ("Начни практикум по приложению 2", "social-architect-dashboards")):
            self.assertEqual(self.found(query), [expected], query)

    def test_sections_are_unique_and_ordered(self):
        numbers = [str(e["section"]) for e in self.book if e.get("section")]
        self.assertEqual(len(numbers), len(set(numbers)))
        chapters = [n for n in numbers if n[0].isdigit()]
        self.assertEqual(chapters, sorted(chapters))
        self.assertEqual(numbers[len(chapters):], ["Приложение 1", "Приложение 2"])

    def test_earlier_titles_still_lead_to_the_section(self):
        """Прежние названия стоят во фразах вызова, которые авторы могли уже вставить в книгу."""
        for title, expected in (
                ("API и порталы открытых данных", "api-open-data"),
                ("Методы анализа данных. Онтограф: от цифрового следа к социальному решению", "creating-ontograph"),
                ("Анализ многомодальных данных для исследования исторической памяти и ценностей на примере «Атласа наследия России»",
                 "mnogomodalnye-dannye-pamyati"),
                ("Анализ данных в управлении образовательными и карьерными траекториями на примере молодежи", "career-trajectories"),
                ("Дашборд социального архитектора", "social-architect-dashboards"),
                ("Конкретный кейс использования инструмента искусственного интеллекта «Дашборд социального архитектора "
                 "как технология сборки и публичной демонстрации»", "social-architect-dashboards")):
            self.assertEqual(self.found(f"Начни практикум по теме {title}"), [expected], title)

    def test_titles_agree_everywhere(self):
        for entry in self.book:
            module = ROOT / "modules" / entry["id"]
            if entry.get("redirect") or not (module / "lesson.json").is_file():
                continue
            route = json.loads((module / "lesson.json").read_text(encoding="utf-8"))
            meta, _ = build.split_frontmatter((module / "module.md").read_text(encoding="utf-8"))
            self.assertEqual(meta["title"], entry["title"], entry["id"])
            if entry["id"] not in ("rosenthal-public-text-analysis", "influence-traces"):  # у уроков 3.2 и 4.4 авторские названия
                self.assertEqual(route["title"], entry["title"], entry["id"])


if __name__ == "__main__":
    unittest.main()
