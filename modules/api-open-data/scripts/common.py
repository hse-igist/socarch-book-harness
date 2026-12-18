"""Общие операции. Файлы проекта живут отдельно от материалов урока.

Происхождение: практикум авторов раздела 2.3 (Илья Яськов, Андрей Шевченко), перенесён при приёмке 16.12.2026.
"""
import csv
import hashlib
import json
import os
import shutil
import sqlite3
import sys
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

MODULE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE_DIR.parents[1]))  # корень практикума
from shared import lesson  # noqa: E402

Error = lesson.LessonError
ROUTE = lesson.load_route(MODULE_DIR)
SEED = MODULE_DIR / ROUTE["seed"]
MODULE = ROUTE["module"]


def root(value):
    path = Path(value).resolve()
    return path.parent.parent if path.name == MODULE and path.parent.name == "practice" else path


def relative(path):
    try:
        return Path(os.path.relpath(path, lesson.ROOT)).as_posix()
    except ValueError:
        return path.as_posix()


def digest(path):
    check = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(256 * 1024), b""):
            check.update(chunk)
    return check.hexdigest()


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def load(path):
    if not path.is_file() or path.stat().st_size > 8000000:
        raise Error("Проверьте наличие и размер файла " + path.name + ".")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise Error("Не удалось прочитать JSON в файле " + path.name + ".") from exc


def safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def table(path, rows, fields):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: safe(row.get(k)) for k in fields})


@contextmanager
def stage(base, prefix=""):
    base.mkdir(exist_ok=True, parents=True)
    final = base / (prefix + uuid4().hex[:12])
    with TemporaryDirectory(dir=base, prefix="working-") as name:
        work = Path(name) / "files"
        work.mkdir()
        yield work, final
        work.rename(final)


class Study:
    def __init__(self, project, db):
        self.project, self.db = project, db
        self.folder = lesson.practice_dir(project, MODULE).resolve()
        # От редакции: у кого урок 2.3 был начат до замены, движок набор уже не копирует.
        if self.folder.is_dir():
            for item in SEED.iterdir():
                if item.name != "README.md" and not (self.folder / item.name).exists():
                    shutil.copyfile(item, self.folder / item.name)

    def runs(self, step):
        return lesson.step_runs(self.db, MODULE, step)

    def active(self, step):
        return lesson.active_step(self.db, ROUTE, step)

    def available(self, step):
        status = lesson.status(self.db, ROUTE)
        completed = {r["step"] for r in status["completed"]}
        if step not in completed and status.get("current", {}).get("id") != step:
            raise Error("Сначала завершите текущий шаг.")

    def check(self, step, slot="baseline"):
        saved = self.runs(step).get(slot)
        if not saved:
            raise Error("Нет сохраненного результата. Повторите действие из карточки текущего шага.")
        result = {}
        for key, rel in saved["files"].items():
            file = (self.folder / rel).resolve()
            if (self.folder not in file.parents or not file.is_file()
                    or digest(file) != saved["sha256"][key]):
                raise Error("Файл изменен или отсутствует. Сверьте сохраненный результат " + rel + ".")
            result[key] = file
        return result

    def register(self, step, files, parameters, mode="local", slot="baseline"):
        lesson.register_run(self.db, self.project, ROUTE, step, slot, parameters, files, mode)
        return {key: relative(path) for key, path in files.items()}


def main(parser, command):
    lesson.use_utf8()
    parser.add_argument("--project", type=Path, required=True, help="папка проекта читателя, например projects/study")
    args = parser.parse_args()
    try:
        project = root(args.project)
        with closing(lesson.connect(project)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            result = command(Study(project, db), args)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (ValueError, csv.Error, OSError, sqlite3.Error) as exc:
        message = lesson.explain(exc) if isinstance(exc, (Error, sqlite3.Error)) else (
            "Проверьте доступ к папке, формат файла и свободное место на диске.")
        print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        return 1
