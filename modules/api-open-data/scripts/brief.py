"""Справка с данными расчета и отдельными суждениями ученика.

Происхождение: практикум авторов раздела 2.3 (Илья Яськов, Андрей Шевченко), перенесён при приёмке 16.12.2026.
"""
import argparse
import html
from pathlib import Path
import re
import sys

from common import Error, dump, load, main, relative, stage
from show import projection

PROMPTS = {"decision":"Что предложить организаторам", "boundary":"Чего не хватает для вывода о молодежи",
           "manual":"Какую строку и что именно я проверил", "agent":"Что выполнил агент",
           "crosscheck":"Какой источник и показатель я проверю дополнительно"}


def number(value):
    if value is None:
        return "нет данных"
    if isinstance(value, str):
        return value or "нет данных"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"{value:,}".replace(",", "\u00a0").replace(".", ",")


def employers_text(report):
    """Сколько работодателей стоит за медианами. Названия не выводятся."""
    known = [g for g in report["top"] if g.get("employers")]
    if not known:
        return report.get("employer_note") or "Число работодателей не подсчитано."
    return "Работодатели в объявлениях. " + " ".join(
        f"{g['sector']}: {g['employers']}, у крупнейшего {number(g['largest_employer_percent'])} % объявлений." for g in known)


def display(report, notes, chosen, record):
    raw = report["data_kind"] == "live"
    mark = ("Выгрузка по состоянию на " + report["retrieved_at_utc"][:10] + " (UTC)" if raw
            else "Условные данные для занятия")
    heading = "Вакансии и выбор направлений профориентации"
    subtitle = report["source"] + " · " + report["region"] if raw else report["source"]
    facts = [("Страниц",str(report["pages_read"])+" из "+str(report["planned_pages"])),
             ("Строк",number(report["rows"])), ("По счетчику",number(report["first_total"])),
             ("Повторов",number(report["duplicates"])), ("Разных вакансий",number(report["unique_vacancies"]))]
    metrics = [report["coverage"].capitalize()+".",
               "Без суммы " + number(report["missing_pay"]) + " из " + number(report["denominator"]) +
               " (" + number(report["missing_percent"]) + " %).",
               "Без отдельного поля муниципалитета " + number(report["without_municipality"]) + ".",
               "Без указания отрасли " + number(report["without_sector"]) + "."]
    if report["stop_reason"]:
        metrics.append(report["stop_reason"])
    if not report["consistent_total"]:
        metrics.append("Последнее значение счетчика " + str(report["last_total"]) + ".")
    if report.get("live_failure"):
        metrics.append("Переход на условный набор. " + report["live_failure"])
    header = ["Отрасль", "Вакансий", "Без суммы", "В расчете", "Медиана нижней границы, руб."]
    rows = [[g["sector"], number(g["vacancies"]), number(g["missing_pay"]), number(g["used"]),
             number(g["median_lower_rub"])] for g in report["top"]]
    method = ("Из объявлений с одним номером оставлена первая запись. Для расчета медианы взяты положительные нижние "
              "границы в рублях. Записи с перепутанными границами исключены из расчета.")
    chosen_note = "Для сравнения выбраны «" + "» и «".join(rows[n-1][0] for n in chosen) + "»."
    if len(chosen) < 2:
        chosen_note = "Для сравнения двух отраслей данных мало."
    method += " " + employers_text(report)
    item = record["fields"]
    sample = (f"Строка {record['number']}. {item['job']} · Страница {item['page']}, запись {item['row']}. "
              f"В исходных полях минимума и максимума стоят {number(item['salary_min'])} и {number(item['salary_max'])}. "
              f"Текст объявления «{item['salary'] or 'пусто'}».")
    origin = "Первый запрос обхода " + report["first_url"] if raw else "Источник примера находится в jobs.json."
    log = "См. журнал pages.json и расчеты в sectors.csv в папке проверки."
    plain = [heading, mark, subtitle, "", *[k+" "+v for k,v in facts], *metrics, "",
             " | ".join(header), *(" | ".join(vals) for vals in rows), method, chosen_note, sample, ""]
    for k, title in PROMPTS.items():
        plain.extend([title, notes[k], ""])
    plain.extend([origin, log])
    esc = html.escape
    cards = "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>" for k,v in facts)
    table = "<thead><tr>" + "".join(f"<th>{esc(k)}</th>" for k in header) + "</tr></thead><tbody>"
    for idx, row in enumerate(rows,1):
        table += ('<tr class="pick">' if idx in chosen else "<tr>") + "".join(
            f'<td data-label="{esc(header[j])}">'+esc(cell)+"</td>" for j,cell in enumerate(row)) + "</tr>"
    table += "</tbody>"
    reflections = "".join(f"<section><h3>{esc(title)}</h3><p>{esc(notes[k])}</p></section>"
                          for k,title in PROMPTS.items())
    values = {"mark":esc(mark), "title":esc(heading), "region":esc(subtitle), "metrics":cards,
              "coverage":esc(" ".join(metrics)), "table":table, "method":esc(method),
              "selected":esc(chosen_note), "sample":esc(sample), "judgment":reflections,
              "origin":esc(origin), "log":esc(log)}
    template = Path(__file__).with_name("report_template.html").read_text(encoding="utf-8")
    result = re.sub(r"\{([a-z]+)\}", lambda m: values.get(m[1], m[0]), template)
    return "\n".join(plain)+"\n", result


def validate(notes, count):
    if not isinstance(notes, dict):
        raise Error("Ответы нужны в виде заполненного листа.")
    for key in PROMPTS:
        if not isinstance(notes.get(key),str) or not 1 <= len(notes[key].strip()) <= 1000:
            raise Error("Запишите собственные слова ученика в поле " + key + ".")
    if type(notes.get("row")) is not int:
        raise Error("Укажите номер проверенной строки.")
    chosen = notes.get("sectors")
    if (not isinstance(chosen,list) or len(chosen) != min(2,count)
            or any(type(n) is not int or not 1 <= n <= count for n in chosen)
            or len(set(chosen)) != len(chosen)):
        raise Error("Укажите номера двух разных отраслей из показанных. Если отраслей меньше, назовите имеющиеся.")
    return chosen


def run(study, args):
    study.active("brief")
    files = study.check("audit")
    report = load(files["summary"])
    token = study.runs("audit")["baseline"]["sha256"]["summary"]
    if not args.notes:
        template = {"audit":token, "row":None, "sectors":[], **{k:"" for k in PROMPTS}}
        with stage(study.folder / "reports" / "draft") as (work, final):
            dump(work / "questions.json", template)
        return {"sheet":relative(final / "questions.json"), "questions":PROMPTS, "summary":report}
    notes = load(args.notes)
    chosen = validate(notes, len(report["top"]))
    if notes.get("audit") != token:
        raise Error("Лист относится к другой выгрузке. Возьмите новый лист из текущего проекта.")
    _, record = projection(study, files, notes["row"])
    text, web = display(report, notes, chosen, record)
    with stage(study.folder / "reports" / "brief") as (work, final):
        dump(work / "answers.json", notes)
        (work / "brief.txt").write_text(text,encoding="utf-8")
        (work / "brief.html").write_text(web,encoding="utf-8")
    names = {"text":"brief.txt", "web":"brief.html", "notes":"answers.json"}
    paths = study.register("brief", {k:final/v for k,v in names.items()},
                           {"row":notes["row"], "sectors":chosen, "audit":token})
    return {"files":paths,"summary":report}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--notes", type=Path)
    sys.exit(main(cli, run))
