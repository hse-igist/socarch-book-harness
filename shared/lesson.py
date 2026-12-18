"""Движок уроков. Агент ведёт урок, эта программа записывает свидетельства и управляет переходами.

Основа: course.py из практикума по открытым API (раздел 2.3), автор раздела.
Здесь он обобщён: один движок на все разделы, прогресс лежит в проекте читателя
и ведётся отдельно по каждому разделу.

Запуск из корня практикума:
    python shared/lesson.py --project projects/<имя> --module <раздел> start
    python shared/lesson.py --project projects/<имя> --module <раздел> status
    python shared/lesson.py --project projects/<имя> --module <раздел> complete --step <код> --assessment <файл>
    python shared/lesson.py --project projects/<имя> --module <раздел> advance
    python shared/lesson.py --project projects/<имя> overview

Результаты урока лежат в projects/<имя>/practice/<раздел>/, прогресс в projects/<имя>/progress.sqlite3.
Базу руками не правят: при ошибке прогресса смотрят status.
"""
import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.console import use_utf8  # noqa: E402

SLOTS = ("baseline", "revision")


class LessonError(ValueError):
    """Ожидаемая ошибка хода урока. Текст показывается как есть."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_route(module_dir: Path) -> dict:
    """Маршрут урока из lesson.json раздела."""
    module_dir = Path(module_dir)
    path = module_dir / "lesson.json"
    try:
        route = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError:
        raise LessonError(f"В разделе {module_dir.name} нет урока (файл lesson.json не найден).")
    except ValueError as exc:
        raise LessonError(f"Файл {path} не читается как JSON: {exc}")
    if not isinstance(route, dict):
        raise LessonError(f"Файл {path} не похож на маршрут урока.")
    route.setdefault("module", module_dir.name)
    steps = route.get("steps")
    if not isinstance(steps, list) or not steps:
        raise LessonError(f"В уроке раздела {route['module']} нет шагов.")
    for step in steps:
        if not isinstance(step, dict) or not step.get("id"):
            raise LessonError(f"В уроке раздела {route['module']} есть шаг без кода: проверьте lesson.json.")
        if not isinstance(step.get("criteria"), list) or not step["criteria"]:
            raise LessonError(f"У шага {step['id']} в уроке раздела {route['module']} нет критериев.")
    return route


def practice_dir(project: Path, module_id: str) -> Path:
    return Path(project) / "practice" / module_id


def connect(project: Path) -> sqlite3.Connection:
    project = Path(project)
    if not project.is_dir():
        raise LessonError(f"Нет папки проекта: {project}")
    if project.resolve().parent.name == "practice":
        raise LessonError(f"Передайте папку проекта (projects/<имя>), а не папку урока: {project}")
    database = sqlite3.connect(project / "progress.sqlite3", timeout=25)
    database.row_factory = sqlite3.Row
    database.executescript("""
        CREATE TABLE IF NOT EXISTS started (
            module TEXT PRIMARY KEY,
            started_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS passed (
            module TEXT,
            step TEXT,
            assessment TEXT NOT NULL,
            passed_at TEXT NOT NULL,
            advanced_at TEXT,
            PRIMARY KEY (module, step)
        );
        CREATE TABLE IF NOT EXISTS runs (
            module TEXT,
            step TEXT,
            slot TEXT,
            record TEXT NOT NULL,
            PRIMARY KEY (module, step, slot)
        );
    """)
    return database


def step_runs(database, module_id: str, step_id: str) -> Dict[str, dict]:
    rows = database.execute("SELECT slot, record FROM runs WHERE module = ? AND step = ?", (module_id, step_id))
    return {row["slot"]: json.loads(row["record"]) for row in rows}


def status(database, route: dict) -> dict:
    """Состояние урока: in_progress, awaiting_advance или finished."""
    module_id, steps = route["module"], route["steps"]
    passed = {
        row["step"]: dict(row)
        for row in database.execute("SELECT step, passed_at, advanced_at FROM passed WHERE module = ?", (module_id,))
    }
    current_index = next(
        (index for index, step in enumerate(steps) if not passed.get(step["id"], {}).get("advanced_at")),
        len(steps),
    )
    completed = [passed[step["id"]] for step in steps if step["id"] in passed]
    result = {"module": module_id, "title": route.get("title", ""), "completed": completed}
    if current_index == len(steps):
        return {**result, "state": "finished"}
    current = steps[current_index]
    following = steps[current_index + 1] if current_index + 1 < len(steps) else None
    if current["id"] in passed and following is None:
        return {**result, "state": "finished"}
    return {
        **result,
        "state": "awaiting_advance" if current["id"] in passed else "in_progress",
        "current": current,
        # О следующем шаге сообщаются только код и название: его карточку и критерии заранее не открывают.
        "next": {"id": following["id"], "title": following.get("title", "")} if following else None,
        "runs": step_runs(database, module_id, current["id"]),
    }


def active_step(database, route: dict, step_id: str) -> dict:
    if step_id not in {step["id"] for step in route["steps"]}:
        raise LessonError(f"В уроке нет шага {step_id}.")
    progress = status(database, route)
    if progress["state"] != "in_progress":
        raise LessonError("Сейчас нет открытого шага для работы. Проверьте status.")
    current = progress["current"]
    if current["id"] != step_id:
        raise LessonError(f"Сначала завершите текущий шаг {current['id']}.")
    return current


PASSPORT = """# Проект: {name}

## Вопрос

## Материал и единица анализа

## Метод и роль ИИ

## Принятые решения

## Что сделано

## Текущий шаг
"""


def ensure_project(project: Path) -> None:
    """Создаёт папку проекта и пустой паспорт, если их ещё нет."""
    project = Path(project)
    project.mkdir(parents=True, exist_ok=True)
    passport = project / "project.md"
    if not passport.exists():
        passport.write_text(PASSPORT.format(name=project.name), encoding="utf-8")


def start(project: Path, module_dir: Path) -> dict:
    """Создаёт проект (если его нет) и папку урока, один раз копирует в неё учебный набор, возвращает состояние."""
    module_dir = Path(module_dir)
    route = load_route(module_dir)
    ensure_project(project)
    folder = practice_dir(project, route["module"])
    with closing(connect(project)) as database, database:
        already = database.execute("SELECT 1 FROM started WHERE module = ?", (route["module"],)).fetchone()
        folder.mkdir(parents=True, exist_ok=True)
        if route.get("seed") and not already:
            seed = (module_dir / route["seed"]).resolve()
            if not seed.is_dir():
                raise LessonError(f"В разделе {route['module']} нет учебного набора {route['seed']}.")
            # README набора написан для автора и редактора: в нём сказано, что заложено в данные.
            # Ученику он не копируется.
            shutil.copytree(seed, folder, dirs_exist_ok=True,
                            ignore=lambda directory, names: ["README.md"] if Path(directory).resolve() == seed else [])
        (folder / "reports").mkdir(exist_ok=True)
        database.execute("INSERT OR IGNORE INTO started (module, started_at) VALUES (?, ?)", (route["module"], utc_now()))
        return {**status(database, route), "practice_dir": folder.as_posix()}


def check_run(database, route: dict, step_id: str, slot: str, params: dict, mode: Optional[str]) -> None:
    """Проверяет, что прогон допустим, ничего не записывая.

    Программа раздела вызывает это до обращения к источнику, чтобы неверный запрос
    не ушёл поставщику и не оставил файлов. mode=None означает «режим ещё не выбран».
    """
    active_step(database, route, step_id)
    if slot not in SLOTS:
        raise LessonError(f"Слот должен быть одним из: {', '.join(SLOTS)}.")
    if slot == "revision":
        baseline = step_runs(database, route["module"], step_id).get("baseline")
        if baseline is None:
            raise LessonError("Сначала выполните исходный запрос в слоте baseline.")
        changes = sum(params.get(key) != baseline["parameters"].get(key) for key in set(params) | set(baseline["parameters"]))
        if changes != 1:
            raise LessonError("Измените ровно один параметр относительно исходного запроса.")
        if mode is not None and mode != baseline["mode"]:
            raise LessonError("Повторите оба запроса в одном режиме получения данных.")


def register_run(database, project: Path, route: dict, step_id: str, slot: str, params: dict,
                 files: Dict[str, Path], mode: str) -> dict:
    """Записывает прогон шага с данными. Пути в files лежат внутри папки урока."""
    check_run(database, route, step_id, slot, params, mode)
    module_id = route["module"]
    folder = practice_dir(project, module_id).resolve()
    relative = {}
    for label, path in files.items():
        resolved = Path(path).resolve()
        if folder not in resolved.parents:
            raise LessonError(f"Файл результата должен лежать в папке урока practice/{module_id}: {path}")
        relative[label] = resolved.relative_to(folder).as_posix()
    record = {
        "parameters": params,
        "mode": mode,
        "files": relative,
        "sha256": {label: sha256(folder / rel) for label, rel in relative.items()},
        "registered_at_utc": utc_now(),
    }
    if slot == "baseline":
        database.execute("DELETE FROM runs WHERE module = ? AND step = ? AND slot = 'revision'", (module_id, step_id))
    database.execute(
        "INSERT OR REPLACE INTO runs (module, step, slot, record) VALUES (?, ?, ?, ?)",
        (module_id, step_id, slot, json.dumps(record, ensure_ascii=False)),
    )
    database.execute("INSERT OR IGNORE INTO started (module, started_at) VALUES (?, ?)", (module_id, utc_now()))
    return record


def verify_runs(database, project: Path, route: dict, step_id: str) -> None:
    runs = step_runs(database, route["module"], step_id)
    if any(slot not in runs for slot in SLOTS):
        raise LessonError("Для завершения шага нужны исходный и повторный запросы.")
    folder = practice_dir(project, route["module"])
    for run in runs.values():
        for label, rel in run["files"].items():
            path = folder / rel
            if not path.is_file() or sha256(path) != run["sha256"][label]:
                raise LessonError(f"Файл результата изменён или отсутствует: {rel}.")


def complete(database, project: Path, route: dict, step_id: str, assessment: Path) -> dict:
    """Принимает подтверждение освоения шага: слова ученика и свидетельство по каждому критерию."""
    step = active_step(database, route, step_id)
    module_id = route["module"]
    if step.get("dataset"):
        verify_runs(database, project, route, step_id)
    folder = practice_dir(project, module_id).resolve()
    assessment_path = Path(assessment).resolve()
    if folder not in assessment_path.parents:
        raise LessonError(f"Сохраните подтверждение ученика в папке урока practice/{module_id}.")
    try:
        data = json.loads(assessment_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise LessonError(f"Подтверждение не найдено или не читается: {assessment}")
    if not isinstance(data, dict):
        raise LessonError("Ожидался объект с ответом ученика и результатами проверки.")
    response, checks = data.get("learner_response"), data.get("checks")
    if not isinstance(response, str) or not response.strip():
        raise LessonError("Требуется содержательный ответ ученика.")
    if not isinstance(checks, dict) or set(checks) != set(step["criteria"]):
        raise LessonError("Требуются свидетельства по всем критериям из карточки: " + ", ".join(step["criteria"]) + ".")
    if any(not isinstance(item, str) or not item.strip() for item in checks.values()):
        raise LessonError("Каждому критерию нужно сопоставить свидетельство из ответа.")
    database.execute(
        "INSERT INTO passed (module, step, assessment, passed_at) VALUES (?, ?, ?, ?)",
        (module_id, step_id, json.dumps({"learner_response": response, "checks": checks}, ensure_ascii=False), utc_now()),
    )
    database.execute("INSERT OR IGNORE INTO started (module, started_at) VALUES (?, ?)", (module_id, utc_now()))
    return status(database, route)


def advance(database, route: dict) -> dict:
    progress = status(database, route)
    if progress["state"] == "finished":
        raise LessonError("Урок уже пройден: переходить некуда.")
    if progress["state"] != "awaiting_advance":
        raise LessonError("Переход откроется после проверки текущего шага.")
    database.execute(
        "UPDATE passed SET advanced_at = ? WHERE module = ? AND step = ?",
        (utc_now(), route["module"], progress["current"]["id"]),
    )
    return status(database, route)


def overview(project: Path, modules_root: Optional[Path] = None) -> List[dict]:
    """Состояние всех начатых уроков проекта: по нему агент понимает, что значит «Продолжим»."""
    modules_root = Path(modules_root) if modules_root else ROOT / "modules"
    result = []
    with closing(connect(project)) as database:
        started = [row["module"] for row in database.execute("SELECT module FROM started ORDER BY started_at")]
        for module_id in started:
            try:
                progress = status(database, load_route(modules_root / module_id))
            except LessonError as exc:
                result.append({"module": module_id, "state": "unavailable", "current": None, "error": str(exc)})
                continue
            current = progress.get("current")
            result.append({"module": module_id, "title": progress["title"], "state": progress["state"],
                           "current": current["id"] if current else None})
    return result


def explain(exc: Exception) -> str:
    """Текст ошибки для читателя и агента."""
    if isinstance(exc, sqlite3.OperationalError) and "locked" in str(exc):
        return "База прогресса занята: другая команда урока ещё выполняется. Дождитесь её завершения и повторите."
    return str(exc)


def main(argv: Optional[List[str]] = None) -> int:
    use_utf8()
    parser = argparse.ArgumentParser(description="Движок уроков практикума.")
    parser.add_argument("--project", required=True, type=Path, help="папка проекта читателя")
    parser.add_argument("--module", help="имя раздела (папка в modules/)")
    parser.add_argument("--module-dir", type=Path, help="путь к папке раздела, если она не в modules/")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("start", help="Начать урок: создать папку урока и показать первый шаг")
    sub.add_parser("status", help="Показать текущий шаг и сохранённые результаты")
    sub.add_parser("advance", help="Перейти к следующему шагу после освоения текущего")
    sub.add_parser("overview", help="Показать состояние всех начатых уроков проекта")
    finish = sub.add_parser("complete", help="Сохранить проверенный ответ ученика")
    finish.add_argument("--step", required=True)
    finish.add_argument("--assessment", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "overview":
            result = overview(args.project)
        else:
            if not args.module and not args.module_dir:
                raise LessonError("Укажите раздел: --module <имя>.")
            module_dir = args.module_dir or ROOT / "modules" / args.module
            if args.command == "start":
                result = start(args.project, module_dir)
            else:
                route = load_route(module_dir)
                with closing(connect(args.project)) as database, database:
                    # Одна запись за раз: агент может запускать команды из разных процессов.
                    database.execute("BEGIN IMMEDIATE" if args.command in {"complete", "advance"} else "BEGIN")
                    if args.command == "complete":
                        result = complete(database, args.project, route, args.step, args.assessment)
                    elif args.command == "advance":
                        result = advance(database, route)
                    else:
                        result = status(database, route)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"error": explain(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
