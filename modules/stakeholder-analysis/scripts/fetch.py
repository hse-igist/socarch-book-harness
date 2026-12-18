"""Два воспроизводимых отбора из одного локального учебного дела.

Происхождение: авторский практикум к параграфу 4.3, перенесён при приёмке 16.12.2026.
"""
import secrets
import sqlite3
import sys

from square import (Arguments, EARLY, LATE, MODULE, NOTICE, ROUTE, diff, error,
                    lesson, prior, read_seed, relative, report, selection, session,
                    tabulate, tally, write_files)


def arguments(argv):
    parser = Arguments(description="Открыть срез условного дела", allow_abbrev=False)
    parser.add_argument("--project", required=True, help="папка проекта читателя")
    parser.add_argument("--step", required=True, choices=("profile", "priority"))
    parser.add_argument("--slot", required=True, choices=lesson.SLOTS)
    parser.add_argument("--mode", choices=("auto", "seed", "live"), default="auto")
    parser.add_argument("--view", choices=("statements", "all"))
    parser.add_argument("--as-of", choices=(EARLY, LATE))
    return parser.parse_args(argv)


def parameters(a):
    if a.step == "profile":
        if not a.view or a.as_of not in (None, EARLY):
            raise lesson.LessonError("В первом шаге задайте --view и сохраните дату 12 мая.")
        if a.slot == "baseline" and a.view != "statements":
            raise lesson.LessonError("Начните с заявлений по 12 мая включительно.")
    else:
        if not a.as_of or a.view not in (None, "all"):
            raise lesson.LessonError("В третьем шаге оставьте все виды документов и задайте --as-of.")
        if a.slot == "baseline" and a.as_of != EARLY:
            raise lesson.LessonError("Покажите сначала все документы по 12 мая включительно.")
    return {"view": a.view or "all", "as_of": a.as_of or EARLY}


def fetch(a):
    params = parameters(a)
    if a.mode == "live":
        raise lesson.LessonError("Дело вымышленное. Сетевого источника нет. Используйте auto или seed.")
    with session(a.project, a.step) as (db, base, folder):
        lesson.check_run(db, ROUTE, a.step, a.slot, params, "seed")
        first = None
        if a.slot == "revision":
            first = prior(folder, lesson.step_runs(db, MODULE, a.step)["baseline"])
        data = selection(read_seed(folder), params)
        dataset = lesson.active_step(db, ROUTE, a.step)["dataset"]
        path = folder / "sources" / dataset / (a.slot + "-" + secrets.token_hex(6))
        path.mkdir(parents=True)
        files = write_files(path, data, params, folder)
        lesson.register_run(db, base, ROUTE, a.step, a.slot, params, files, "seed")
        result = {"дело": NOTICE, "режим": "Локальный учебный набор", "mode": "seed",
                  "parameters": params, "документов": len(data["records"]),
                  "упоминания в документах": tally(data),
                  "файлы": {key: relative(val) for key, val in files.items()},
                  "запрос": "case.json?as_of=" + params["as_of"] + "&view=" + params["view"]}
        rows = tabulate(data)
        if first is not None:
            result["сравнение"] = diff(first, data)
            rows = [r for r in rows if r["id"] in result["сравнение"]["добавлены"]]
        result["новые строки" if first else "строки"] = rows
    return result


def main(argv=None):
    lesson.use_utf8()
    try:
        report(fetch(arguments(argv)))
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        return error(exc)


if __name__ == "__main__":
    sys.exit(main())
