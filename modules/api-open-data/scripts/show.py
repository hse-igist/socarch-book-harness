"""Показ сохраненных фактов текущего или пройденного шага.

Происхождение: практикум авторов раздела 2.3 (Илья Яськов, Андрей Шевченко), перенесён при приёмке 16.12.2026.
"""
import argparse
import csv
from pathlib import Path
import sys

from common import Error, ROUTE, lesson, load, main, relative
import jobs


def projection(study, files, number=None):
    """Сопоставить вывод с оригиналом, не печатая остальное содержимое карточки."""
    report = load(files["summary"])
    if number is not None and not 1 <= number <= report["rows"]:
        raise Error("Укажите номер записи из таблицы проверенной выдачи.")
    if study:
        study.check("queries")
        study.check("queries", "revision")
    folder = files["summary"].parent
    log = load(files["pages"])
    seen = 0
    example = None
    for row in log:
        parent = study.folder if row["relative_to"] == "module" else folder
        supplied = (parent / row["directory"]).resolve()
        if parent.resolve() not in supplied.parents:
            raise Error("Неверный путь в журнале страниц.")
        paths = {k: supplied / name for k, name in jobs.PAGE_FILES.items()}
        for key in jobs.PAGE_FILES:
            if not paths[key].is_file() or jobs.digest(paths[key]) != row[key + "_sha256"]:
                raise Error("Изменился файл страницы. Проверьте журнал и повторите обход.")
        if number is not None and seen < number <= seen + row["row_count"]:
            _, _, items = jobs.read_page(paths)
            item = items[number-seen-1]
            example = {"number":number, "file":relative(paths["raw"]),
                       "path":"results.vacancies[" + str(number-seen-1) + "].vacancy",
                       "fields":item}
        seen += row["row_count"]
    if number is not None:
        with files["records"].open(encoding="utf-8-sig", newline="") as stream:
            line = next((v for v in csv.DictReader(stream) if v["number"] == str(number)), None)
        if not line or not example or line["id"] != example["fields"]["id"]:
            raise Error("Указанную строку не удалось сопоставить с оригиналом.")
        example["calculation"] = {k: line[k] for k in ("duplicate","pay_case","missing_pay","lower_rub")}
    return report, example


def run(study, args):
    step = args.step
    study.available(step)
    if args.row is not None and step != "audit":
        raise Error("Номер записи можно выбрать на шаге audit.")
    if step == "source":
        cards = Path(__file__).with_name("sources.json")
        return {"step":step, "cards":load(cards), "file":relative(cards),
                "terms":jobs.TERMS, "example":relative(study.folder / "source-note.md")}
    if step == "queries":
        result = {"step": step}
        samples = []
        for slot in lesson.SLOTS:
            if slot not in study.runs(step):
                raise Error("Сначала выполните оба запроса.")
            files = study.check(step, slot)
            note, _, rows = jobs.read_page(files)
            result[slot] = dict(jobs.summary(note, rows), files={k:relative(f) for k,f in files.items()})
            samples.append(rows)
        result["comparison"] = jobs.compare(*samples)
        return result
    audit_files = study.check("audit")
    report, record = projection(study, audit_files, args.row)
    if step == "audit":
        # От редакции: выбранная читателем строка записывается повторным прогоном шага.
        # Без расчёта и без выбора строки движок не закроет шаг, и справка не останется без данных.
        progress = lesson.status(study.db, ROUTE)
        if record and progress["state"] == "in_progress" and progress["current"]["id"] == "audit":
            chosen = dict(study.runs("audit")["baseline"]["parameters"], row=args.row)
            study.register("audit", audit_files, chosen, slot="revision")
        return {"step":step, "parameters":study.runs(step)["baseline"]["parameters"],
                "summary":report, "record":record,
                "files":{k:relative(f) for k,f in audit_files.items()}}
    files = study.check("brief")
    return {"step":step, "parameters":study.runs(step)["baseline"]["parameters"],
            "summary":report, "brief":files["text"].read_text(encoding="utf-8"),
            "files":{k:relative(f) for k,f in files.items()}}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--step", choices=("source","queries","audit","brief"), required=True)
    cli.add_argument("--row", type=int)
    sys.exit(main(cli, run))
