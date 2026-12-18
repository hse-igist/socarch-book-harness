"""Работа с условным делом. Используются только локальные файлы.

Происхождение: авторский практикум к параграфу 4.3, перенесён при приёмке 16.12.2026.
"""
import csv
import json
import os
import sqlite3
import sys
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parents[1]
ROOT = MODULE_DIR.parents[1]  # корень практикума
sys.path.insert(0, str(ROOT))
from shared import lesson  # noqa: E402

ROUTE = lesson.load_route(MODULE_DIR)
MODULE = ROUTE["module"]
SEED = MODULE_DIR / ROUTE["seed"]
SEED_NAME = SEED.relative_to(ROOT).as_posix()
EARLY = "2025-05-12"
LATE = "2025-05-15"
KINDS = {"statement": "Заявление", "action": "Действие",
         "meeting": "Встреча", "mandate": "Полномочие"}
FIELDS = ["id", "date", "kind", "title", "actor", "target", "members", "text"]
NOTICE = "Условное учебное дело. Все участники и документы вымышлены. Сеть не используется."


class Arguments(ArgumentParser):
    def error(self, message):
        raise lesson.LessonError("Проверьте команду и значения параметров по карточке текущего шага.")


def relative(path):
    try:
        return Path(os.path.relpath(path, ROOT)).as_posix()
    except ValueError:
        # На другом диске общего относительного пути нет.
        return Path(path).name


def report(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def error(exc):
    if isinstance(exc, lesson.LessonError):
        info = str(exc)
    elif isinstance(exc, sqlite3.Error):
        info = "Не удалось прочитать прогресс. Закройте другие запуски урока и повторите команду."
    elif os.name == "nt" and isinstance(exc, OSError) and len(str(exc.filename or "")) >= 248:
        info = "Путь к результатам слишком длинный. Перенесите папку практикума вместе с проектом ближе к корню диска."
    else:
        info = "Не удалось прочитать или сохранить материалы. Проверьте путь и доступ к папке проекта."
    print(json.dumps({"error": " ".join(info.split())}, ensure_ascii=False), file=sys.stderr)
    return 1


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


@contextmanager
def session(project, step):
    # Принимается папка проекта; папка урока, как у автора, тоже подходит.
    folder = Path(project).resolve()
    if folder.name != MODULE or folder.parent.name != "practice":
        folder = lesson.practice_dir(folder, MODULE)
    base = folder.parent.parent
    if not (base / "progress.sqlite3").is_file() or not folder.is_dir():
        raise lesson.LessonError("Сначала начните практикум командой запуска урока.")
    with closing(lesson.connect(base)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        lesson.active_step(db, ROUTE, step)
        yield db, base, folder


def read_seed(folder):
    case = folder / "case.json"
    if not case.is_file() or not (SEED / "case.json").is_file():
        raise lesson.LessonError("В папке занятия нет case.json. Восстановите его из " + SEED_NAME + ".")
    if lesson.sha256(case) != lesson.sha256(SEED / "case.json"):
        raise lesson.LessonError("Учебное дело изменено. Восстановите исходный case.json из " + SEED_NAME + ".")
    return json.loads(case.read_text(encoding="utf-8-sig"))


def selection(case, params):
    records = [row for row in case["records"] if row["date"] <= params["as_of"]
               and (params["view"] == "all" or row["kind"] == "statement")]
    return {**case, "as_of": params["as_of"], "records": records}


def tabulate(data):
    actors = {a["id"]: a["name"] for a in data["actors"]}
    def name(code):
        return code + " " + actors[code] if code else ""
    return [dict(row, kind=KINDS[row["kind"]], actor=name(row["actor"]),
                 target=name(row["target"]), members=", ".join(map(name, row["members"])))
            for row in data["records"]]


def tally(data):
    counts = {a["id"]: 0 for a in data["actors"]}
    for row in data["records"]:
        for code in {row["actor"], row["target"], *row["members"]} - {""}:
            counts[code] += 1
    return {item["id"] + " " + item["name"]: counts[item["id"]] for item in data["actors"]}


def prior(folder, run):
    for key, name in run["files"].items():
        file = (folder / name).resolve()
        if (folder not in file.parents or not file.is_file()
                or lesson.sha256(file) != run["sha256"][key]):
            raise lesson.LessonError("Файл исходного запроса изменён или отсутствует. Повторите исходный запрос.")
    return json.loads((folder / run["files"]["raw"]).read_text(encoding="utf-8"))


def diff(old, new):
    left = {d["id"] for d in old["records"]}
    right = {d["id"] for d in new["records"]}
    return {"было": len(left), "стало": len(right), "разность": len(right) - len(left),
            "добавлены": sorted(right - left), "убраны": sorted(left - right)}


def write_files(dest, data, params, folder):
    raw = dest / "response.json"
    table = dest / "table.csv"
    source = dest / "source.json"
    write_json(raw, data)
    with table.open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(tabulate(data))
    reference = SEED_NAME + "/case.json"
    guide = SEED_NAME + "/Справка.md"
    write_json(source, {
        "source": "Практикум «Анализ стейкхолдеров». Условное дело «Сквер у школы»",
        "data_kind": "synthetic", "documentation": guide, "data_page": reference,
        "terms": guide, "terms_note": NOTICE + " Сохраняйте пометку об условности.",
        "requested_url": reference + "?as_of=" + params["as_of"] + "&view=" + params["view"],
        "response_url": reference, "parameters": params, "retrieved_at_utc": None,
        "http_status": None, "content_type": "application/json", "mode": "seed",
        "snapshot_file": reference, "live_failure": "", "raw_file": raw.name,
        "raw_sha256": lesson.sha256(raw), "table_sha256": lesson.sha256(table),
        "seed_sha256": lesson.sha256(folder / "case.json"), "row_count": len(data["records"]),
        "prepared_at_utc": lesson.utc_now()
    })
    return {"raw": raw, "table": table, "source": source}
