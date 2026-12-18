"""Урок раздела 2.3, присланный авторами (вакансии «Работы России», новая редакция параграфа).

Класс AuthorsChecks перенесён из tests/test_practicum.py авторского практикума: пути и запуск приведены
к общему практикуму, проверки те же. Ниже проверки общего практикума. Тесты в сеть не обращаются.

Программы раздела (common, fetch, jobs, show и другие) связаны импортами по коротким именам, которые есть
и в других разделах. Поэтому они загружаются изолированно: sys.modules и sys.path возвращаются как были.
"""
import argparse
import csv
import importlib
import json
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from helpers import ROOT

import build
from shared import lesson, topics

MODULE = "api-open-data"
M = ROOT / "modules" / MODULE
INBOX = ROOT / "inbox" / "open-api-practicum-rf"  # папка inbox не хранится в репозитории
PROGRAMS = ("common", "jobs", "fetch", "audit", "show", "brief", "project")


def load_isolated():
    saved_modules = {name: sys.modules.pop(name, None) for name in PROGRAMS}
    saved_path = list(sys.path)
    sys.path.insert(0, str(M / "scripts"))
    try:
        return [importlib.import_module(name) for name in PROGRAMS]
    finally:
        sys.path[:] = saved_path
        for name in PROGRAMS:
            sys.modules.pop(name, None)
            if saved_modules[name] is not None:
                sys.modules[name] = saved_modules[name]


common, jobs, fetch, audit, show, brief, project = load_isolated()


class AuthorsChecks(unittest.TestCase):
    """Проверки авторов."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "Папка проекта"
        self.route = lesson.load_route(M)
        lesson.start(self.root, M)
        self.db = lesson.connect(self.root)
        self.addCleanup(self.db.close)
        self.study = common.Study(self.root,self.db)
        self.folder = self.study.folder
        self.reports = self.folder/"reports"
        offline = patch.object(jobs,"request",side_effect=AssertionError("Тест не должен обращаться в сеть"))
        self.http = offline.start()
        self.addCleanup(offline.stop)

    def api(self, slot="baseline", limit=10, mode="seed", region=jobs.YAR):
        with self.db:
            return fetch.execute(self.study, argparse.Namespace(step="queries",slot=slot,
                                limit=limit,mode=mode,region=region))

    def saved(self, step, number=None):
        return show.run(self.study,argparse.Namespace(step=step,row=number))

    def pass_step(self, name, advance=True):
        current = lesson.status(self.db, self.route)["current"]
        self.assertEqual(current["id"],name)
        path = self.reports/f"assessment-{name}.json"
        common.dump(path,{"learner_response":"Пробный ответ.", "checks":{
            key:"Пробное свидетельство для проверки движка." for key in current["criteria"]}})
        with self.db:
            status = lesson.complete(self.db,self.root,self.route,name,path)
            if advance and status["state"] != "finished":
                status = lesson.advance(self.db,self.route)
            return status

    def prepare(self):
        self.pass_step("source")
        self.api()
        self.api("revision",20)
        self.pass_step("queries")

    def collect(self, pages=None):
        with self.db:
            return audit.run(self.study,argparse.Namespace(pages=pages,all=False))

    def test_cards_and_seed(self):
        self.assertFalse((self.folder/"README.md").exists())
        self.assertTrue((self.folder/"jobs.json").is_file())
        self.assertEqual(self.saved("source")["cards"][1]["last_change"],"2014-09-19")
        for step in self.route["steps"]:
            card = (M/step["guide"]).read_text(encoding="utf-8")
            self.assertIn("Вопрос ученику",card)
            for key in step["criteria"]:
                self.assertIn(chr(96)+key+chr(96),card)
        self.assertNotIn("contact", (self.folder/"jobs.json").read_text(encoding="utf-8"))
        self.assertFalse((M/"snapshots").exists())

    def test_guard_and_resume(self):
        with self.assertRaises(lesson.LessonError):
            self.api()
        with self.assertRaises(lesson.LessonError):
            self.saved("audit")
        with self.assertRaises(lesson.LessonError):
            lesson.advance(self.db,self.route)
        path=self.reports/"bad.json"
        common.dump(path,{"learner_response":"Проба","checks":{}})
        with self.assertRaisesRegex(lesson.LessonError,"критериям"):
            lesson.complete(self.db,self.root,self.route,"source",path)
        self.assertEqual(self.pass_step("source",False)["state"],"awaiting_advance")
        self.assertEqual(lesson.start(self.root, M)["state"],"awaiting_advance")

    def test_offline_walk_and_verify_answer(self):
        self.saved("source")
        self.pass_step("source")
        self.api()
        with self.assertRaises(lesson.LessonError):
            self.pass_step("queries")
        self.api("revision",20)
        result = self.saved("queries")
        self.assertEqual(result["comparison"]["added_ids"],10)
        self.assertEqual(result["revision"]["data_kind"],"synthetic-local")
        self.pass_step("queries")
        summary=self.collect()["summary"]
        self.assertEqual([summary[k] for k in ("rows","unique_vacancies","duplicates","missing_pay",
                                              "pages_read","missing_percent")],[46,45,1,3,3,6.67])
        self.assertEqual([g["median_lower_rub"] for g in summary["top"]],[60000,50000,45500])
        self.assertEqual(summary["top"][0]["used"],13)
        self.assertEqual(summary["gaps"][0]["first_minus_second_rub"],10000)
        self.assertEqual(self.saved("audit",4)["record"]["calculation"]["lower_rub"],"")
        self.assertEqual(self.saved("audit",21)["record"]["calculation"]["duplicate"],"1")
        self.assertEqual(self.saved("audit",25)["record"]["fields"]["salary_min"],72000)
        self.pass_step("audit")
        blank = brief.run(self.study,argparse.Namespace(notes=None))
        sheet = common.load(ROOT/blank["sheet"])
        path = self.reports/"answers.json"
        common.dump(path,sheet)
        with self.assertRaisesRegex(lesson.LessonError,"слова ученика"):
            brief.run(self.study,argparse.Namespace(notes=path))
        sheet.update({k:"Пробный ответ <пример>." for k in brief.PROMPTS})
        sheet.update(row=4,sectors=[1,2])
        common.dump(path,sheet)
        with self.db:
            brief.run(self.study,argparse.Namespace(notes=path))
        report=self.saved("brief")
        self.assertIn("Условные",report["brief"])
        self.assertIn("&lt;пример&gt;", (ROOT/report["files"]["web"]).read_text(encoding="utf-8"))
        self.assertEqual(self.pass_step("brief")["state"],"finished")
        self.assertEqual(lesson.start(self.root, M)["state"],"finished")
        self.http.assert_not_called()

    def test_reject_before_source_or_files(self):
        self.pass_step("source")
        with self.assertRaises(lesson.LessonError):
            self.api("revision",20)
        self.api()
        before=set(self.folder.rglob("*"))
        with patch.object(jobs,"obtain") as provider:
            for limit,mode,region in [(10,"auto",jobs.YAR),(20,"live",jobs.YAR),
                                      (10,"auto","7700000000000"),(20,"auto","7700000000000")]:
                with self.assertRaises(lesson.LessonError):
                    self.api("revision",limit,mode,region)
            provider.assert_not_called()
        self.assertEqual(before,set(self.folder.rglob("*")))

    def test_auto_carries_failure_into_second_passport(self):
        self.pass_step("source")
        self.http.side_effect = jobs.SourceError("Пробный отказ сети.")
        self.api(mode="auto")
        self.api("revision",20,"auto")
        self.http.assert_called_once()
        for slot in lesson.SLOTS:
            files = self.study.check("queries",slot)
            note = common.load(files["source"])
            self.assertEqual(note["live_failure"],"Пробный отказ сети.")
            self.assertEqual(note["data_kind"],"synthetic-local")
            self.assertIsNone(note["retrieved_at_utc"])
            self.assertIsNone(note["snapshot_file"])
            self.assertIsNone(note["response_url"])
            self.assertEqual(note["table_sha256"],common.digest(files["table"]))
            self.assertEqual(note["raw_sha256"],common.digest(files["raw"]))

    def reply(self,limit,offset=0,total=46):
        raw,_ = jobs.example(self.study,jobs.parameters(jobs.YAR,limit,offset))
        packet = json.loads(raw)
        packet["meta"]["total"]=total
        for item in packet["results"]["vacancies"]:
            item["vacancy"]["region"]["region_code"] = jobs.YAR
            item["vacancy"]["contact_list"] = ["TEST-CONTACT-EXCLUDED"]
        return json.dumps(packet).encode("utf8"),{"retrieved_at_utc":"2030-05-01T00:00:00+00:00",
                  "response_url":"https://example.invalid","http_status":200,"content_type":"application/json"}

    def test_refuse_mixed_modes_and_drop_contacts(self):
        self.pass_step("source")
        self.http.side_effect = [self.reply(10),jobs.SourceError("Нет сети.")]
        first=self.api(mode="auto")
        self.assertNotIn("TEST-CONTACT-EXCLUDED",str(first))
        self.assertNotIn("TEST-CONTACT-EXCLUDED", (ROOT/first["files"]["table"]).read_text(encoding="utf-8-sig"))
        before=set(self.folder.rglob("*"))
        with self.assertRaisesRegex(lesson.LessonError,"оба запроса"):
            self.api("revision",20,"auto")
        self.assertEqual(before,set(self.folder.rglob("*")))
        self.assertNotIn("revision",self.study.runs("queries"))

    def test_incomplete_and_changed_counter(self):
        self.pass_step("source")
        self.http.side_effect = [self.reply(10),self.reply(20),self.reply(20,1,48)]
        self.api(mode="live")
        self.api("revision",20,"auto")
        self.pass_step("queries")
        report=self.collect()["summary"]
        self.assertFalse(report["consistent_total"])
        self.assertIn("изменился", report["stop_reason"])
        self.assertEqual(report["pages_read"],2)
        self.assertNotIn("TEST-CONTACT-EXCLUDED",str(self.saved("audit",25)))

    def test_detect_tampering(self):
        self.prepare()
        self.collect()
        files=self.study.check("audit")
        page=files["summary"].parent/"pages"/"00002"/"response.json"
        page.write_text("{}",encoding="utf8")
        with self.assertRaisesRegex(lesson.LessonError,"файл страницы"):
            self.saved("audit")
        self.study.check("queries")["table"].write_text("changed",encoding="utf8")
        with self.assertRaisesRegex(lesson.LessonError,"изменен"):
            self.saved("queries")

    def test_scope_and_handoff(self):
        self.prepare()
        report = self.collect(1)["summary"]
        self.assertEqual((report["rows"],report["unique_vacancies"]),(20,20))
        self.assertFalse(report["rows_match"])
        export=self.study.check("audit")
        self.assertEqual(common.load(export["source"])["data_kind"],"synthetic-local")
        with export["headlines"].open(encoding="utf-8-sig") as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len(rows),20)
        self.assertEqual(set(rows[0]),{"text","source","date","record_id"})

    def test_salary_rules_and_unknown_values(self):
        def pay(lo,hi,currency="руб.",text=""):
            return audit.payment({"salary_min":lo,"salary_max":hi,"currency":currency,"salary":text})
        self.assertEqual(pay(0,0)[0],1)
        self.assertEqual(pay(None,None,text="от 54000")[0],0)
        self.assertIsNone(pay(0,36000)[2])
        self.assertIsNone(pay(72000,55000)[2])
        self.assertIsNone(pay(2000,3000,"USD")[2])
        self.assertIsNone(pay(50000,51000,"")[2])
        self.assertEqual(pay("40 000",0)[2],40000)
        self.assertEqual(pay(43000,43000)[2],43000)
        self.assertEqual(common.safe("=1+1"),"'=1+1")

    def test_employers_behind_the_median_are_counted_but_not_named(self):
        """Медиана отрасли может описывать одного работодателя: урок показывает их число и долю крупнейшего."""
        def with_companies(limit, offset=0):
            raw, info = self.reply(limit, offset)
            packet = json.loads(raw)
            for n, item in enumerate(packet["results"]["vacancies"]):
                item["vacancy"]["company"] = {"inn": "770000000001", "name": "ИП Придуманная Фамилия"} if n % 4 else {"name": "ООО Пример"}
            return json.dumps(packet).encode("utf8"), info
        self.pass_step("source")
        self.http.side_effect = [with_companies(10), with_companies(20), with_companies(20, 1)]
        self.api(mode="live")
        self.api("revision", 20, "auto")
        self.pass_step("queries")
        result = self.collect()
        self.assertIsNone(result["summary"]["employer_note"])
        for group in result["summary"]["top"]:
            self.assertIn(group["employers"], (1, 2))
            self.assertEqual(group["employer_unknown"], 0)
            self.assertEqual(group["largest_employer_percent"], round(100 * group["largest_employer"] / group["vacancies"], 1))
        self.assertIn("у крупнейшего", brief.employers_text(result["summary"]))
        files = self.study.check("audit")
        shown = json.dumps(result, ensure_ascii=False) + json.dumps(self.saved("audit", 4), ensure_ascii=False)
        for name in ("summary", "records", "sectors", "headlines"):
            shown += files[name].read_text(encoding="utf-8-sig")
        for secret in ("Придуманная", "ООО Пример", "770000000001"):
            self.assertNotIn(secret, shown)

    def test_missing_employers_are_reported_honestly(self):
        self.prepare()
        report = self.collect()["summary"]
        self.assertIn("нет сведений о работодателе", report["employer_note"])
        self.assertTrue(all(g["employers"] is None and g["largest_employer_percent"] is None for g in report["top"]))
        self.assertEqual(brief.employers_text({"top": [{"sector": "x"}]}), "Число работодателей не подсчитано.")  # сводка прежней версии

    def test_compare_portals_by_year(self):
        sample = [{"portal":source,"owner":"Учебный источник","url":f"https://{source}.invalid/{year}",
                   "updated":"2025-01-10","territory":"Пример","year":year,"indicator":"Пример",
                   "unit":"ед.","value":year-2000} for source in ("first","second") for year in range(2021,2024)]
        path = self.reports/"source-series.csv"
        common.table(path,sample,project.COLUMNS)
        rows,result=project.align(path)
        self.assertEqual(result["a"]["change_in_own_units"],"2")
        self.assertEqual(len(rows),3)
        common.table(path,sample[:-1],project.COLUMNS)
        with self.assertRaisesRegex(lesson.LessonError,"трех общих"):
            project.align(path)
        sample[-1]["unit"]="тыс."
        common.table(path,sample,project.COLUMNS)
        with self.assertRaisesRegex(lesson.LessonError,"единица"):
            project.align(path)

    def test_project_full_and_page_failure(self):
        self.prepare()
        self.collect()
        self.saved("audit",4)  # в общем практикуме выбранная строка обязательна
        self.pass_step("audit")
        self.pass_step("brief")
        opts=argparse.Namespace(action="jobs",region=jobs.YAR,limit=20,all=True)
        self.http.side_effect=[self.reply(20),self.reply(20,1),self.reply(20,2)]
        result=project.run(self.study,opts)
        self.assertTrue(result["summary"]["rows_match"])
        titles = ROOT/result["headlines"]
        meta = common.load(titles.with_name("source.json"))
        self.assertTrue((titles.parent/meta["page_log"]).is_file())
        self.assertEqual(common.digest(titles),meta["table_sha256"])
        self.assertTrue((ROOT/result["folder"]/"pages"/"00001"/"source.json").exists())
        self.http.side_effect=[self.reply(20),jobs.SourceError("Пробный отказ")]
        partial=project.run(self.study,opts)
        self.assertIn("Пробный отказ",partial["summary"]["stop_reason"])
        self.assertEqual(partial["summary"]["rows"],20)

    def test_cli_with_shared_folder(self):
        result=subprocess.run([sys.executable,"-B","modules/api-open-data/scripts/show.py","--project",str(self.folder),
                               "--step","source"],cwd=ROOT,capture_output=True,text=True,encoding="utf-8")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)["step"],"source")


def card_commands(text):
    return [line for block in re.findall(r"```\n(.*?)\n```", text, re.S)
            for line in block.splitlines() if line.startswith("python ")]


class HarnessChecks(unittest.TestCase):
    """Проверки общего практикума."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name) / "projects" / "проба"
        self.folder = lesson.practice_dir(self.project, MODULE)
        self.route = lesson.load_route(M)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", *map(str, args)], cwd=ROOT, capture_output=True,
                              text=True, encoding="utf-8")

    def ok(self, *args):
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def refused(self, *args):
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 1, result.stdout)
        return json.loads(result.stderr)["error"]

    def program(self, name):
        return f"modules/{MODULE}/scripts/{name}.py"

    def engine(self, *args):
        return ("shared/lesson.py", "--project", self.project, "--module", MODULE, *args)

    def assessment(self, step):
        codes = next(s for s in self.route["steps"] if s["id"] == step)["criteria"]
        path = self.folder / "reports" / f"assessment-{step}.json"
        path.write_text(json.dumps({"learner_response": "Проба.", "checks": {c: "Проба." for c in codes}}), encoding="utf-8")
        return self.engine("complete", "--step", step, "--assessment", path)

    def finish(self, step):
        state = self.ok(*self.assessment(step))["state"]
        if state != "finished":
            self.ok(*self.engine("advance"))
        return state

    def by_card(self, line):
        """Команда карточки как есть: меняются только папка проекта, режим и команда запуска Python."""
        line = line.replace("<папка проекта>", self.project.as_posix())
        args = shlex.split(line)[1:]
        return self.ok(*args, *(["--mode", "seed"] if args[0].endswith("fetch.py") else []))

    def card(self, step):
        return (M / f"lessons/{step}.md").read_text(encoding="utf-8")

    def reach_audit(self):
        self.ok(*self.engine("start"))
        self.finish("source")
        for line in card_commands(self.card("queries")):
            self.by_card(line)
        self.finish("queries")

    def test_module_passes_check(self):
        errors, _ = build.check(ROOT)
        self.assertEqual([e for e in errors if MODULE in e], [])
        entry = next(e for e in build.load_book(ROOT) if e["id"] == MODULE)
        self.assertEqual(entry["status"], "open")
        self.assertEqual(self.route["title"], entry["title"])
        self.assertIn(f'authors: "{entry["authors"]}"', (M / "module.md").read_text(encoding="utf-8"))

    def test_authors_title_finds_the_section(self):
        found = topics.find_topic(build.load_book(ROOT), "Открытые API и порталы открытых данных")
        self.assertEqual([e["id"] for e in found], [MODULE])

    def test_route_keeps_authors_steps_and_criteria(self):
        self.assertEqual({s["id"]: s["criteria"] for s in self.route["steps"]}, {
            "source": ["method", "passport"], "queries": ["parameter", "coverage"],
            "audit": ["inclusion", "comparison", "completeness"], "brief": ["boundary", "roles", "crosscheck"]})

    @unittest.skipUnless(INBOX.is_dir(), "архив авторов не хранится в репозитории")
    def test_criteria_and_questions_are_verbatim(self):
        for step in self.route["steps"]:
            theirs = (INBOX / step["guide"]).read_text(encoding="utf-8")
            ours = self.card(step["id"])
            tail = theirs[theirs.index("## Критерии"):]
            self.assertTrue(ours.endswith(tail), step["id"])
            self.assertEqual(ours.split("\n")[:3], theirs.split("\n")[:3])

    def test_no_traces_of_old_lesson_or_standalone_paths(self):
        self.assertEqual({p.name for p in (M / "lessons").glob("*.md")},
                         {"source.md", "queries.md", "audit.md", "brief.md", "data-sources.md", "api-keys.md"})
        for path in [*(M / "lessons").glob("*.md"), M / "module.md", M / "setup.md"]:
            text = path.read_text(encoding="utf-8")
            for old in ("key-pair", "practice/open-api", "PROJECT.md", "--mode snapshot", "python scripts/", "results/",
                        "world-bank.md", "source-audit"):
                self.assertNotIn(old, text, f"{path.name}: {old}")
            for line in card_commands(text):
                self.assertIn("--project <папка проекта>", line)
                self.assertTrue((ROOT / shlex.split(line)[1]).is_file(), line)

    def test_whole_lesson_by_card_commands(self):
        self.ok(*self.engine("start"))
        self.assertFalse((self.folder / "README.md").exists())
        for line in card_commands(self.card("source")):
            self.by_card(line)
        self.finish("source")
        for line in card_commands(self.card("queries")):
            self.by_card(line)
        self.finish("queries")
        for line in card_commands(self.card("audit")):
            self.by_card(line)
        self.finish("audit")
        blank, final, shown = card_commands(self.card("brief"))
        sheet = json.loads((ROOT / self.by_card(blank)["sheet"]).read_text(encoding="utf-8"))
        sheet.update({key: "Проба." for key in brief.PROMPTS}, row=4, sectors=[1, 2])
        (self.folder / "reports/answers.json").write_text(json.dumps(sheet, ensure_ascii=False), encoding="utf-8")
        self.by_card(final)
        self.assertIn("Условные данные", self.by_card(shown)["brief"])
        self.assertEqual(self.finish("brief"), "finished")
        self.assertEqual({p.name for p in self.project.iterdir()}, {"practice", "progress.sqlite3", "project.md"})

    def test_audit_cannot_be_closed_without_calculation_and_row(self):
        """У авторов шаг закрывался без расчёта, и справку было уже не составить."""
        self.reach_audit()
        self.assertIn("исходный и повторный", self.refused(*self.assessment("audit")))
        self.ok(self.program("audit"), "--project", self.project)
        self.ok(self.program("show"), "--project", self.project, "--step", "audit")
        self.assertIn("исходный и повторный", self.refused(*self.assessment("audit")))
        self.ok(self.program("show"), "--project", self.project, "--step", "audit", "--row", "4")
        # Другую строку можно выбрать взамен; новый расчёт требует выбрать строку заново.
        self.ok(self.program("show"), "--project", self.project, "--step", "audit", "--row", "25")
        self.ok(self.program("audit"), "--project", self.project)
        self.assertIn("исходный и повторный", self.refused(*self.assessment("audit")))
        self.ok(self.program("show"), "--project", self.project, "--step", "audit", "--row", "21")
        self.assertEqual(self.finish("audit"), "awaiting_advance")
        # После перехода показ остаётся доступен и ничего не записывает.
        self.ok(self.program("show"), "--project", self.project, "--step", "audit", "--row", "4")
        with closing(lesson.connect(self.project)) as db:
            self.assertEqual(lesson.step_runs(db, MODULE, "audit")["revision"]["parameters"]["row"], 21)

    def test_lesson_started_before_replacement_gets_the_seed(self):
        with closing(self.started()) as db:
            self.assertEqual(lesson.status(db, self.route)["current"]["id"], "source")
        self.assertFalse((self.folder / "jobs.json").exists())
        self.ok(*self.engine("start"))
        self.ok(self.program("show"), "--project", self.project, "--step", "source")
        self.assertTrue((self.folder / "jobs.json").is_file())
        self.assertTrue((self.folder / "source-note.md").is_file())
        self.assertFalse((self.folder / "README.md").exists())

    def started(self):
        (self.folder / "reports").mkdir(parents=True)
        db = lesson.connect(self.project)
        with db:
            db.execute("INSERT INTO started (module, started_at) VALUES (?, ?)", (MODULE, "2026-11-26T11:47:41+00:00"))
        return db

    def test_changed_seed_is_refused(self):
        self.ok(*self.engine("start"))
        self.finish("source")
        (self.folder / "jobs.json").write_text("[]", encoding="utf-8")
        error = self.refused(self.program("fetch"), "--project", self.project, "--step", "queries",
                             "--slot", "baseline", "--limit", "10", "--mode", "seed")
        self.assertIn("jobs.json", error)

    def test_project_is_required(self):
        for name in ("fetch", "audit", "show", "brief", "project"):
            result = self.run_cli(self.program(name))
            self.assertEqual(result.returncode, 2, name)
            self.assertIn("--project", result.stderr, name)

    def test_passport_calls_the_seed_by_its_name(self):
        self.reach_audit()
        result = self.ok(self.program("show"), "--project", self.project, "--step", "queries")
        for slot in lesson.SLOTS:
            self.assertEqual((result[slot]["mode"], result[slot]["data_kind"]), ("seed", "synthetic-local"))
            self.assertIsNone(result[slot]["requested_url"])
