"""Открыть сохранённые документы для второго шага и построить рабочую тетрадь.

Происхождение: авторский практикум к параграфу 4.3, перенесён при приёмке 16.12.2026.
"""
import csv
import json
import sqlite3
import sys
from pathlib import Path

from square import (Arguments, MODULE, NOTICE, ROUTE, diff, error, lesson, prior,
                    relative, report, session)


def show(project):
    with session(project, "matrix") as (db, base, folder):
        lesson.verify_runs(db, base, ROUTE, "profile")
        runs = lesson.step_runs(db, MODULE, "profile")
        data = {key: prior(folder, runs[key]) for key in lesson.SLOTS}
        result = {"дело": NOTICE, "сравнение": diff(data["baseline"], data["revision"])}
        for key in lesson.SLOTS:
            paths = {k: folder / name for k, name in runs[key]["files"].items()}
            with paths["table"].open(encoding="utf-8-sig", newline="") as table:
                rows = list(csv.DictReader(table))
            result[key] = {"parameters": runs[key]["parameters"],
                           "файлы": {k: relative(p) for k, p in paths.items()},
                           "таблица": rows}
        template = Path(__file__).with_name("workbook.html").read_text(encoding="utf-8")
        if template.count("__CASE_JSON__") != 1:
            raise lesson.LessonError("Проверьте исходный шаблон тетради в папке scripts.")
        payload = json.dumps(data["revision"], ensure_ascii=False).replace("<", "\\u003c")
        html = template.replace("__CASE_JSON__", payload)
        page = folder / "matrix.html"
        if page.exists() and page.read_bytes() != html.encode("utf-8"):
            raise lesson.LessonError("В папке уже есть другая matrix.html. Сохраните её отдельно.")
        if not page.exists():
            page.write_bytes(html.encode("utf-8"))
        result["тетрадь"] = relative(page)
    return result


def main(argv=None):
    lesson.use_utf8()
    parser = Arguments(description="Показать два сохранённых среза и открыть матрицу")
    parser.add_argument("--project", required=True)
    parser.add_argument("--step", choices=("matrix",), required=True)
    try:
        args = parser.parse_args(argv)
        report(show(args.project))
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        return error(exc)


if __name__ == "__main__":
    sys.exit(main())
