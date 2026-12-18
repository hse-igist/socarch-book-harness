"""Общие помощники тестов."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "tools"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

HEADINGS = ["Что получится", "Маршрут", "Чек-лист", "Указания помощнику"]

DEMO_FRONTMATTER = """---
id: demo
title: Учебный раздел
authors: Тест
summary: Раздел для тестов
reads: [project.md, corpus/]
writes: [reports/, logs/]
requires: []
next: []
tool_access: procedure
updated: 2026-11-26
---
"""

LAYOUT = """# Папка проекта

| Имя | Что лежит |
|---|---|
| `project.md` | паспорт |
| `progress.sqlite3` | прогресс уроков |
| `practice/` | учебные результаты |
| `sources/` | исходное |
| `corpus/` | корпус |
| `codebook/` | книга |
| `prompts/` | инструкции |
| `gold/` | эталон |
| `labels/` | разметка |
| `reports/` | отчёты |
| `logs/` | записи о прогонах |
"""


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8")


def edit(path: Path, old: str, new: str) -> None:
    text = read(path)
    assert old in text, f"в {path} нет строки {old!r}"
    write(path, text.replace(old, new))


def make_repo(tmp: Path) -> Path:
    """Минимальный валидный репозиторий с одним разделом demo."""
    repo = Path(tmp) / "repo"
    write(repo / "book.yaml", '- section: "9.9"\n  id: demo\n  title: Учебный раздел\n  authors: Тест\n  status: open\n')
    write(repo / "core/project-layout.md", LAYOUT)
    body = "".join(f"## {h}\n\nТекст части.\n\n" for h in HEADINGS)
    write(repo / "modules/demo/module.md", DEMO_FRONTMATTER + "\n" + body)
    write(repo / "modules/demo/setup.md", "Маршрут на своей задаче.\n")
    write(repo / "README.md", "# Практикум\n\n<!-- sections:start -->\n<!-- sections:end -->\n")
    return repo


def load_script(name: str, module: str = "ai-text-coding"):
    """Загружает скрипт раздела по имени файла без расширения."""
    path = ROOT / "modules" / module / "scripts" / f"{name}.py"
    prefix = "cta" if module == "ai-text-coding" else module.replace("-", "_")
    spec = importlib.util.spec_from_file_location(f"{prefix}_{name}", path)
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = loaded
    spec.loader.exec_module(loaded)
    return loaded
