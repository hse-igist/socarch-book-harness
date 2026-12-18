"""Проверка разделов практикума и обновление таблицы тем в README.

Запуск из корня репозитория:
    python tools/build.py check   проверить разделы
    python tools/build.py build   проверить и обновить таблицу тем в README
"""
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from simpleyaml import parse_records, split_frontmatter  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.console import use_utf8  # noqa: E402

STATUSES = ["empty", "development", "open", "tested", "ready"]
STATUS_LABELS = {"empty": "практикума нет", "development": "в разработке", "open": "доступен", "tested": "проверен", "ready": "готов"}
NO_LESSON = ("empty", "development")  # урока в этой копии нет: папка раздела не обязательна
TOOL_ACCESS = ["open", "on-request", "closed", "procedure"]
REQUIRED_FIELDS = ["id", "title", "authors", "summary", "reads", "writes", "requires", "next", "tool_access", "updated"]
REQUIRED_HEADINGS = ["Что получится", "Указания помощнику"]
TABLE_START = "<!-- sections:start -->"
TABLE_END = "<!-- sections:end -->"
ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")
LAYOUT_RE = re.compile(r"^\| `([a-z0-9./-]+)` \|", re.M)


def load_book(root: Path) -> List[Dict[str, object]]:
    return parse_records((Path(root) / "book.yaml").read_text(encoding="utf-8"))


def load_layout(root: Path) -> Set[str]:
    return set(LAYOUT_RE.findall((Path(root) / "core" / "project-layout.md").read_text(encoding="utf-8")))


def _as_list(value) -> List[str]:
    if isinstance(value, list):
        return value
    return [value] if value else []


def _module_files(module_dir: Path) -> List[Path]:
    skip = {"examples", "snapshots"}
    return sorted(p for p in module_dir.rglob("*.md") if not skip & set(p.relative_to(module_dir).parts))


def _check_module(root: Path, module_dir: Path, entry: Optional[dict], book_ids: Set[str],
                  layout: Set[str], errors: List[str], warnings: List[str]) -> None:
    rel = module_dir.relative_to(root).as_posix()
    module_md = module_dir / "module.md"
    if not module_md.exists():
        if entry and entry.get("status") in NO_LESSON:
            warnings.append(f"{rel}: папка раздела есть, а module.md ещё нет (урока по теме пока нет)")
        else:
            errors.append(f"{rel}: нет module.md")
        return
    try:
        meta, body = split_frontmatter(module_md.read_text(encoding="utf-8"))
    except ValueError as exc:
        errors.append(f"{rel}/module.md: {exc}")
        return

    for field in REQUIRED_FIELDS:
        if field not in meta:
            errors.append(f"{rel}/module.md: нет поля {field}")
    if meta.get("id") != module_dir.name:
        errors.append(f"{rel}/module.md: id «{meta.get('id')}» не совпадает с папкой «{module_dir.name}»")
    present = set(re.findall(r"^## (.+?)\s*$", body, re.M))
    for heading in REQUIRED_HEADINGS:
        if heading not in present:
            errors.append(f"{rel}/module.md: нет части «{heading}»")
    if "tool_access" in meta and meta["tool_access"] not in TOOL_ACCESS:
        errors.append(f"{rel}/module.md: недопустимое значение tool_access «{meta['tool_access']}»")
    for field in ("requires", "next"):
        for other in _as_list(meta.get(field)):
            if other not in book_ids:
                errors.append(f"{rel}/module.md: в поле {field} неизвестный раздел {other}")
    for field in ("reads", "writes"):
        for folder in _as_list(meta.get(field)):
            if folder not in layout:
                errors.append(f"{rel}/module.md: папки «{folder}» из поля {field} нет в project-layout.md")

    _check_lesson(module_dir, rel, errors)

    todo_files = [p for p in _module_files(module_dir) if "TODO(" in p.read_text(encoding="utf-8")]
    if todo_files:
        names = ", ".join(p.relative_to(root).as_posix() for p in todo_files)
        if entry and entry.get("status") == "ready":
            errors.append(f"{rel}: TODO при статусе ready ({names})")
        else:
            warnings.append(f"{rel}: остались пометки TODO ({names})")


def _check_lesson(module_dir: Path, rel: str, errors: List[str]) -> None:
    """Урок раздела: маршрут согласован с карточками, снимки и учебный набор на месте."""
    lesson_json = module_dir / "lesson.json"
    manifest = module_dir / "snapshots" / "manifest.json"
    has_dataset_steps = False
    has_seed = False
    if not lesson_json.exists() and (module_dir / "lessons").is_dir():
        errors.append(f"{rel}: есть папка lessons, но нет lesson.json")
    if lesson_json.exists():
        try:
            route = json.loads(lesson_json.read_text(encoding="utf-8-sig"))
            steps = route["steps"]
            if not isinstance(steps, list) or not all(isinstance(step, dict) for step in steps):
                raise TypeError("шаги должны быть списком объектов")
        except (ValueError, KeyError, TypeError) as exc:
            errors.append(f"{rel}/lesson.json: файл не читается как маршрут урока ({exc})")
            return
        has_seed = bool(route.get("seed"))
        if route.get("module", module_dir.name) != module_dir.name:
            errors.append(f"{rel}/lesson.json: module «{route.get('module')}» не совпадает с папкой «{module_dir.name}»")
        seen = set()
        for step in steps:
            step_id = step.get("id", "")
            if not step_id:
                errors.append(f"{rel}/lesson.json: у шага нет кода (поле id)")
            has_dataset_steps = has_dataset_steps or bool(step.get("dataset"))
            if step_id in seen:
                errors.append(f"{rel}/lesson.json: шаг {step_id} повторяется")
            seen.add(step_id)
            criteria = step.get("criteria") or []
            if not criteria:
                errors.append(f"{rel}/lesson.json: у шага {step_id} нет критериев")
            guide = step.get("guide", "")
            card = module_dir / guide
            if not guide or not card.is_file():
                errors.append(f"{rel}: нет карточки {guide}")
                continue
            text = card.read_text(encoding="utf-8")
            for code in criteria:
                if f"`{code}`" not in text:
                    errors.append(f"{rel}: в карточке {guide} нет критерия {code}")
        seed = route.get("seed")
        if seed and not (module_dir / seed).is_dir():
            errors.append(f"{rel}: нет папки seed {seed}")
    # Урок на учебном наборе (поле seed) в сеть не ходит: снимки ему не нужны.
    if has_dataset_steps and not has_seed and not manifest.exists():
        errors.append(f"{rel}: у урока есть шаги с данными, но нет snapshots/manifest.json: без снимков урок не пройти без сети")
    if manifest.exists():
        try:
            entries = json.loads(manifest.read_text(encoding="utf-8-sig"))
            listed = {entry.get("file", "") for entry in entries.values()}
        except (ValueError, AttributeError) as exc:
            errors.append(f"{rel}/snapshots/manifest.json: файл не читается ({exc})")
            return
        for name in sorted(listed):
            if not (module_dir / "snapshots" / name).is_file():
                errors.append(f"{rel}: нет файла снимка {name}")
        for path in sorted((module_dir / "snapshots").iterdir()):
            if path.is_file() and path.name != "manifest.json" and path.name not in listed:
                errors.append(f"{rel}: снимок {path.name} не перечислен в manifest.json")


def check(root: Path) -> Tuple[List[str], List[str]]:
    """Возвращает (ошибки, предупреждения). Каждая строка имеет вид «путь: сообщение»."""
    root = Path(root)
    errors, warnings = [], []
    try:
        book = load_book(root)
    except (OSError, ValueError) as exc:
        return [f"book.yaml: {exc}"], []
    try:
        layout = load_layout(root)
    except OSError as exc:
        return [f"core/project-layout.md: {exc}"], []

    seen: Dict[str, dict] = {}
    for entry in book:
        entry_id = str(entry.get("id", ""))
        if entry_id in seen:
            errors.append(f"book.yaml: раздел {entry_id} повторяется")
            continue
        seen[entry_id] = entry
        if not ID_RE.match(entry_id):
            errors.append(f"book.yaml: недопустимое имя раздела «{entry_id}» (нужны строчные латинские буквы, цифры и дефис)")
        if entry.get("status") not in STATUSES:
            errors.append(f"book.yaml: у раздела {entry_id} неизвестный статус «{entry.get('status')}»")
    book_ids = set(seen)

    for entry_id, entry in seen.items():
        redirect = entry.get("redirect")
        if redirect:
            if redirect not in book_ids:
                errors.append(f"book.yaml: у раздела {entry_id} переадресация на неизвестный раздел {redirect}")
            continue
        if entry.get("status") in STATUSES and entry.get("status") not in NO_LESSON:
            if not (root / "modules" / entry_id).is_dir():
                errors.append(f"book.yaml: у раздела {entry_id} статус «{entry.get('status')}», но нет папки раздела modules/{entry_id}")

    modules_dir = root / "modules"
    if modules_dir.is_dir():
        for module_dir in sorted(p for p in modules_dir.iterdir() if p.is_dir()):
            if module_dir.name not in book_ids:
                errors.append(f"modules/{module_dir.name}: раздела нет в book.yaml")
            _check_module(root, module_dir, seen.get(module_dir.name), book_ids, layout, errors, warnings)
    return errors, warnings


def render_sections_table(root: Path) -> str:
    """Таблица тем для README по записям book.yaml."""
    lines = ["| Параграф | Тема | Раздел | Статус |", "|---|---|---|---|"]
    for entry in load_book(root):
        if entry.get("redirect"):
            continue
        section = entry.get("section") or "служебный"
        status = STATUS_LABELS.get(entry.get("status"), str(entry.get("status")))
        lines.append(f"| {section} | {entry.get('title', '')} | {entry['id']} | {status} |")
    return "\n".join(lines)


def build(root: Path) -> List[str]:
    """Обновляет таблицу тем в README. Возвращает список ошибок."""
    root = Path(root)
    readme = root / "README.md"
    text = readme.read_text(encoding="utf-8") if readme.exists() else ""
    if TABLE_START not in text or TABLE_END not in text:
        return [f"README.md: нет строк {TABLE_START} и {TABLE_END} для таблицы тем"]
    head, rest = text.split(TABLE_START, 1)
    tail = rest.split(TABLE_END, 1)[1]
    readme.write_text(f"{head}{TABLE_START}\n{render_sections_table(root)}\n{TABLE_END}{tail}", encoding="utf-8")
    return []


def _report(errors: List[str], warnings: List[str]) -> None:
    for line in warnings:
        print(f"предупреждение: {line}")
    for line in errors:
        print(f"ошибка: {line}")
    print(f"Ошибок: {len(errors)}, предупреждений: {len(warnings)}.")


def main(argv: List[str], root: Optional[Path] = None) -> int:
    use_utf8()
    root = Path(root) if root else ROOT
    if argv not in (["check"], ["build"]):
        print(__doc__.strip())
        return 2
    errors, warnings = check(root)
    if not errors and argv == ["build"]:
        errors = build(root)
    _report(errors, warnings)
    if not errors and argv == ["build"]:
        print("Таблица тем в README.md обновлена.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
