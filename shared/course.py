"""Проход по темам в порядке учебника: что пройдено и какая тема следующая.

Порядок тем берётся из book.yaml, состояние уроков из прогресса проекта.
Записывается только пропуск темы: файл course.json в папке проекта.
Темы, у которых урока ещё нет (статус empty или development), пропускаются; новый раздел встаёт в маршрут сам.

Запуск из корня практикума:
    python shared/course.py --project projects/<имя>                  с чего продолжить
    python shared/course.py --project projects/<имя> --after <раздел>  тема после указанной
    python shared/course.py --project projects/<имя> --skip <раздел>   пропустить тему и назвать следующую
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

from shared import lesson  # noqa: E402
from shared.console import use_utf8  # noqa: E402

SERVICE = "start"  # служебная тема «Первый запуск»: урока в ней нет
NO_LESSON = ("empty", "development")  # практикума нет или он в разработке


def _position(book: List[Dict[str, object]], name: str) -> int:
    ids = [str(entry.get("id", "")) for entry in book]
    seen = set()
    while name in ids and name not in seen:
        seen.add(name)
        entry = book[ids.index(name)]
        if not entry.get("redirect"):
            return ids.index(name)
        name = str(entry["redirect"])
    raise lesson.LessonError(f"В оглавлении нет темы {name}.")


def _states(project: Path, modules_root: Path) -> Dict[str, dict]:
    """Состояние начатых уроков. Если проекта или прогресса ещё нет, ничего не создаётся."""
    if not (Path(project) / "progress.sqlite3").is_file():
        return {}
    return {item["module"]: item for item in lesson.overview(project, modules_root)}


def _read_skipped(project: Path) -> List[str]:
    path = Path(project) / "course.json"
    if not path.is_file():
        return []
    try:
        names = json.loads(path.read_text(encoding="utf-8-sig"))["skipped"]
    except (ValueError, KeyError, TypeError):
        names = None
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise lesson.LessonError("Файл course.json в папке проекта не читается: в нём записаны пропущенные темы.")
    return names


def skip(book: List[Dict[str, object]], project: Path, modules_root: Path, name: str) -> dict:
    """Запоминает, что читатель пропустил тему, и называет следующую после неё."""
    name = str(book[_position(book, name)]["id"])
    names = _read_skipped(project)
    lesson.ensure_project(project)
    if name not in names:
        (Path(project) / "course.json").write_text(
            json.dumps({"skipped": names + [name]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return overview(book, project, modules_root, name)


def overview(book: List[Dict[str, object]], project: Path, modules_root: Path, after: Optional[str] = None) -> dict:
    start = _position(book, after) if after else -1
    states, passed_over = _states(project, modules_root), _read_skipped(project)
    topics, empty = [], []
    for index, entry in enumerate(book):
        if entry.get("redirect") or entry.get("id") == SERVICE:
            continue
        topic = {"section": entry.get("section", ""), "id": entry["id"], "title": entry.get("title", ""),
                 "status": entry.get("status", "")}
        if entry.get("status") in NO_LESSON:
            empty.append((index, topic))
            continue
        steps = [step["id"] for step in lesson.load_route(Path(modules_root) / str(entry["id"]))["steps"]]
        found = states.get(str(entry["id"]))
        state = "not_started" if found is None else found["state"]
        passed = len(steps) if state == "finished" else 0
        if found and found.get("current") in steps:
            passed = steps.index(found["current"]) + (state == "awaiting_advance")
        topics.append((index, {**topic, "state": state, "steps_passed": passed, "steps": len(steps)}))
    open_now = [(index, topic) for index, topic in topics if topic["state"] in ("in_progress", "awaiting_advance")]
    left = [(index, topic) for index, topic in topics
            if topic["state"] != "finished" and topic["id"] not in passed_over and index != start]
    # С --after сначала вперёд по учебнику, затем к тому, что осталось позади. Без него первая непройденная тема.
    order = [pair for pair in left if pair[0] > start] + [pair for pair in left if pair[0] < start]
    following = order[0] if order else None
    between = [topic for index, topic in empty if following and start < index < following[0]]
    return {"next": following[1] if following else None, "in_progress": [topic for _, topic in open_now],
            "finished": sum(topic["state"] == "finished" for _, topic in topics), "available": len(topics),
            "skipped_by_reader": [topic for _, topic in topics if topic["id"] in passed_over and topic["state"] != "finished"],
            "without_practicum": between, "topics": [topic for _, topic in topics]}


def main(argv: Optional[List[str]] = None) -> int:
    use_utf8()
    parser = argparse.ArgumentParser(description="Проход по темам в порядке учебника.")
    parser.add_argument("--project", required=True, type=Path, help="папка проекта читателя; её может ещё не быть")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--after", help="имя раздела, после которого нужна следующая тема")
    group.add_argument("--skip", help="имя раздела, который читатель решил пропустить")
    args = parser.parse_args(argv)
    from simpleyaml import parse_records
    try:
        book = parse_records((ROOT / "book.yaml").read_text(encoding="utf-8"))
        modules = ROOT / "modules"
        result = (skip(book, args.project, modules, args.skip) if args.skip
                  else overview(book, args.project, modules, args.after))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"error": lesson.explain(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
