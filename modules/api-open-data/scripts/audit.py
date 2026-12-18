"""Постраничная выгрузка, проверка повторов и расчет медиан.

Происхождение: практикум авторов раздела 2.3 (Илья Яськов, Андрей Шевченко), перенесён при приёмке 16.12.2026.
Редакция добавила число работодателей и долю крупнейшего по отраслям.
"""
import argparse
import csv
import math
import re
import sys
import time
from collections import Counter, defaultdict
from statistics import median

from common import Error, ROUTE, dump, lesson, main, stage, table, safe
import jobs

CHECK_FIELDS = jobs.FIELDS + ["duplicate", "missing_pay", "pay_case", "lower_rub"]
GROUP_FIELDS = ["sector", "vacancies", "missing_pay", "used", "excluded", "median_lower_rub",
                "employers", "largest_employer", "largest_employer_percent", "employer_unknown"]


def positive(raw):
    if isinstance(raw, str):
        raw = raw.strip().replace(" ", "").replace("\xa0", "").replace(",", ".")
        if not re.fullmatch(r"\d{1,12}(?:\.\d{1,2})?", raw):
            return None
        raw = float(raw)
    if type(raw) not in (int, float) or not 0 < raw < 1e12:
        return None
    return int(raw) if int(raw) == raw else raw


def payment(row):
    lo = positive(row.get("salary_min"))
    hi = positive(row.get("salary_max"))
    money = str(row.get("currency") or "").casefold().strip(" \t.<>«»\"")
    if not lo and not hi:
        text = str(row.get("salary") or "")
        if re.search(r"[1-9]", text):
            return 0, "сумма только в тексте", None
        return 1, "нет суммы", None
    if money not in {"руб", "рублей", "р", "rub", "rur", "₽"}:
        return 0, "валюта требует проверки", None
    if not lo:
        return 0, "только верхняя граница", None
    if hi and hi < lo:
        return 0, "границы перепутаны", None
    if not hi and row.get("salary_max") not in (None, "", 0, "0", "0.0", "0.00"):
        return 0, "проверить верхнюю границу", None
    return 0, ("только нижняя граница" if not hi else "одно значение" if hi == lo else "диапазон"), lo


class Statistics:
    def __init__(self):
        self.seen = set()
        self.counts = Counter()
        self.cases = Counter()
        self.sectors = Counter()
        self.missing = Counter()
        self.pay = defaultdict(list)
        self.employers = defaultdict(Counter)
        self.examples = {}
        self.per_sector = {}
        self.duplicates = []

    def include(self, row, employer=None):
        self.counts["rows"] += 1
        n = self.counts["rows"]
        key = row["id"]
        repeat = key in self.seen
        absent, kind, salary = payment(row)
        checked = dict(row, duplicate=int(repeat), missing_pay=absent, pay_case=kind,
                       lower_rub=salary if not repeat else None)
        if repeat:
            self.counts["duplicates"] += 1
            if len(self.duplicates) < 4:
                self.duplicates.append({"number": n, "id": key})
            return checked
        self.seen.add(key)
        self.counts["missing_pay"] += absent
        self.counts["without_municipality"] += not row["municipality"]
        self.counts["without_employment"] += not row["employment"]
        self.counts["without_sector"] += not row["sector"]
        self.counts["usable_lower"] += salary is not None
        self.counts["titles"] += bool(row["job"])
        self.cases[kind] += 1
        self.examples.setdefault(kind, n)
        if row["sector"]:
            sector = row["sector"]
            self.sectors[sector] += 1
            self.per_sector.setdefault(sector, n)
            self.missing[sector] += absent
            self.employers[sector][employer] += 1
            if salary is not None:
                self.pay[sector].append(salary)
        return checked

    def groups(self):
        result = []
        for sector in sorted(self.sectors, key=lambda k: (-self.sectors[k], k.casefold())):
            values = self.pay[sector]
            n = self.sectors[sector]
            known = Counter({k: v for k, v in self.employers[sector].items() if k is not None})
            largest = max(known.values()) if known else None
            result.append({"sector": sector, "vacancies": n, "missing_pay": self.missing[sector],
                           "used": len(values), "excluded": n - len(values),
                           "median_lower_rub": median(values) if values else None,
                           "employers": len(known) or None, "largest_employer": largest,
                           "largest_employer_percent": round(100*largest/n, 1) if largest else None,
                           "employer_unknown": self.employers[sector][None]})
        return result

    def report(self):
        n = len(self.seen)
        groups = self.groups()[:3]
        gaps = []
        for i, left in enumerate(groups):
            for j, right in enumerate(groups[i+1:], i+1):
                a, b = left["median_lower_rub"], right["median_lower_rub"]
                gaps.append({"first": i+1, "second": j+1,
                             "first_minus_second_rub": round(a-b, 2) if a is not None and b is not None else None})
        return {**{k: self.counts[k] for k in ("rows", "duplicates", "missing_pay", "without_sector",
                 "without_employment", "without_municipality", "usable_lower", "titles")},
                "unique_vacancies": n, "denominator": n,
                "missing_percent": round(100*self.counts["missing_pay"]/n, 2) if n else None,
                "employer_note": (None if any(g["employers"] for g in groups) else
                                  "В записях нет сведений о работодателе: сколько их за медианой, неизвестно."),
                "pay_cases": dict(self.cases), "top": groups, "gaps": gaps,
                "example_numbers": dict(self.examples), "example_duplicates": self.duplicates,
                "sector_examples": [self.per_sector[g["sector"]] for g in groups]}


def coverage(page_notes, report, stop):
    total = page_notes[0]["total"]
    limit = page_notes[0]["parameters"]["limit"]
    planned = math.ceil(total / limit)
    counts = [p["total"] for p in page_notes]
    lengths = [p["row_count"] for p in page_notes]
    n = len(page_notes)
    lengths_ok = all(size == min(limit, max(total - i*limit, 0)) for i, size in enumerate(lengths))
    stable = len(set(counts)) == 1
    matched = n == planned and report["rows"] == total and stable and lengths_ok and not stop
    return {"first_total": total, "last_total": counts[-1], "consistent_total": stable,
            "planned_pages": planned, "pages_read": n, "page_size": limit,
            "all_page_lengths_match": lengths_ok, "rows_match": report["rows"] == total,
            "rows_minus_counter": report["rows"]-total,
            "unique_minus_counter": report["unique_vacancies"]-total, "stop_reason": stop,
            "coverage": ("неполная или меняющаяся выдача" if not matched else
                         "число строк совпало со счетчиком, есть повторы" if report["duplicates"] else
                         "счетчик и номера согласованы")}


def writer(file, fields):
    output = csv.DictWriter(file, fieldnames=fields)
    output.writeheader()
    return output


def collect(study, first, work, maximum):
    # Исходный запрос нужен только для сравнения. В обход входит повторный запрос.
    first_note, total, initial = jobs.read_page(first)
    params = first_note["parameters"]
    demo = first_note["mode"] == "seed"
    limit = params["limit"]
    expected = math.ceil(total/limit)
    if not initial:
        raise Error("В первой странице нет записей. Сначала выберите регион с вакансиями.")
    pages = min(maximum, expected) if maximum is not None else expected
    records, log, stop = Statistics(), [], None
    export = work / "export"
    export.mkdir()
    with (work / "records.csv").open("w", newline="", encoding="utf-8-sig") as rows_file, \
            (export / "headlines.csv").open("w", newline="", encoding="utf-8-sig") as titles_file:
        stored = writer(rows_file, ["number"] + CHECK_FIELDS)
        titles = writer(titles_file, ["record_id", "date", "source", "text"])
        previous = None
        for offset in range(pages):
            if offset == 0:
                note, rows = first_note, initial
                marks = jobs.employers(first["raw"].read_bytes())
                local_first = work in first["source"].parents
                directory = first["source"].parent.relative_to(work if local_first else study.folder).as_posix()
            else:
                current = jobs.parameters(params["region"], limit, offset)
                if not demo:
                    time.sleep(0.4)
                try:
                    page = jobs.obtain(study, current, first_note["mode"], first_note["live_failure"])
                except jobs.SourceError as exc:
                    stop = f"Страница {offset + 1}. {exc}"
                    break
                directory = "pages/" + str(offset+1).zfill(5)
                page_dir = work / directory
                page_dir.mkdir(parents=True)
                note = jobs.write_page(page_dir, current, page)
                rows = page[4]
                marks = jobs.employers(page[1])
            source_file = first["source"] if not offset else work / directory / "source.json"
            log.append({"directory": directory, "relative_to": "module" if offset == 0 and not local_first else "report",
                        "source_sha256": jobs.digest(source_file),
                        **{k: note[k] for k in ("total", "row_count", "parameters", "raw_sha256",
                            "table_sha256", "requested_url", "retrieved_at_utc", "example_url")}})
            for row in rows:
                checked = records.include(row, marks.get(row["id"]))
                stored.writerow({"number": records.counts["rows"], **{k: safe(v) for k, v in checked.items()}})
                if not checked["duplicate"] and row["job"]:
                    titles.writerow({"record_id": row["id"], "date": safe(row["created"]),
                                     "source": note["source"], "text": safe(row["job"])})
            keys = tuple(row["id"] for row in rows)
            if not rows or keys == previous:
                stop = "Получена пустая страница или страница целиком повторилась."
                break
            previous = keys
            if note["total"] != total:
                stop = "Во время обхода изменился общий счетчик."
                break
            if len(rows) != min(limit, total-offset*limit):
                stop = "Число записей на странице отличается от ожидаемого."
                break
    if not stop and pages < expected:
        stop = "Достигнут выбранный предел числа страниц."
    report = records.report()
    report.update(coverage(log, report, stop))
    report.update({"source": first_note["source"], "data_kind": first_note["data_kind"],
                   "mode": first_note["mode"], "region": initial[0]["region"], "live_failure": first_note["live_failure"],
                   "region_requested": params["region"], "first_url": None if demo else first_note["requested_url"],
                   "retrieved_at_utc": first_note["retrieved_at_utc"], "last_received_utc": log[-1]["retrieved_at_utc"],
                   "prepared_at_utc": lesson.utc_now()})
    dump(work / "pages.json", log)
    table(work / "sectors.csv", records.groups(), GROUP_FIELDS)
    dump(work / "summary.json", report)
    dump(export / "source.json", {**{k: report[k] for k in ("source","mode","data_kind","region",
        "retrieved_at_utc","last_received_utc","prepared_at_utc","first_total","pages_read","coverage")},
        "description": "Только заголовки объявлений с разными номерами. Дата создания из карточки.",
        "documentation": jobs.DOC, "page_log": "../pages.json", "terms_note": first_note["terms_note"],
        "row_count": records.counts["titles"], "table_sha256": jobs.digest(export / "headlines.csv")})
    return report


def run(study, args):
    after = lesson.status(study.db, ROUTE)["state"] == "finished"
    if after:
        raise Error("Для повторного полного обхода используйте режим «Моя задача» (setup.md раздела).")
    study.active("audit")
    study.check("queries")
    first = study.check("queries", "revision")
    if args.pages is not None and not 1 <= args.pages <= 100:
        raise Error("Укажите от 1 до 100 страниц либо выберите полный обход.")
    maximum = args.pages
    if not args.all and maximum is None and study.runs("queries")["revision"]["mode"] == "live":
        maximum = 2
    with stage(study.folder / "reports" / "audit") as (work, final):
        report = collect(study, first, work, maximum)
    names = {"summary":"summary.json", "records":"records.csv", "pages":"pages.json", "sectors":"sectors.csv",
             "headlines":"export/headlines.csv", "source":"export/source.json"}
    paths = study.register("audit", {k: final / v for k, v in names.items()}, {"pages_limit": maximum})
    return {"files": paths, "summary": report}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    limits = cli.add_mutually_exclusive_group()
    limits.add_argument("--pages", type=int)
    limits.add_argument("--all", action="store_true")
    sys.exit(main(cli, run))
