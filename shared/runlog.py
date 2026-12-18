"""Запись о прогоне: что, чем и с какими настройками обработано.

Формат один для всех разделов и описан в core/project-layout.md.
"""
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Optional

MODES = {"script": "скрипт", "agent": "агент в диалоге"}
REQUIRED = ("module", "mode", "model")
LABELS = [
    ("params", "Параметры"),
    ("inputs", "Входные версии"),
    ("processed", "Обработано"),
    ("rejected", "Отклонено проверками"),
    ("reports", "Показатели"),
    ("human_check", "Проверено человеком"),
    ("notes", "Примечания"),
]


def _value(value) -> str:
    if isinstance(value, dict):
        return "; ".join(f"{k} {v}" for k, v in value.items())
    return "" if value is None else str(value)


def corpus_version(project_dir: Path, texts: Optional[Path] = None) -> str:
    """Версия корпуса для записи о прогоне. Её номер раздел corpus-preparation пишет в corpus/version.json.

    Если размечается сам файл корпуса, он сверяется с контрольной суммой версии.
    """
    folder = Path(project_dir) / "corpus"
    try:
        saved = json.loads((folder / "version.json").read_text(encoding="utf-8"))
        number, expected = saved["версия"], saved["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        return "версия не указана"
    main = folder / "texts.csv"
    if texts is not None and Path(texts).resolve() != main.resolve():
        return f"в проекте версия {number}, размечен отдельный файл {Path(texts).name}"
    if not main.is_file() or hashlib.sha256(main.read_bytes()).hexdigest() != expected:
        return f"версия не указана: файл корпуса изменён после фиксации версии {number}"
    return f"версия {number}"


def write_run_record(project_dir: Path, record: dict) -> Path:
    """Создаёт файл записи в logs/ проекта и возвращает путь к нему."""
    missing = [key for key in REQUIRED if not record.get(key)]
    if missing:
        raise ValueError(f"в записи о прогоне не хватает: {', '.join(missing)}")
    if record["mode"] not in MODES:
        raise ValueError(f"неизвестный способ «{record['mode']}», допустимы: {', '.join(MODES)}")

    now = datetime.now()
    lines = [
        f"Дата прогона: {record.get('date') or now.strftime('%Y-%m-%d %H:%M')}",
        f"Раздел: {record['module']}",
        f"Способ: {MODES[record['mode']]}",
        f"Модель и версия: {record['model']}",
    ]
    lines += [f"{label}: {_value(record.get(key))}" for key, label in LABELS]

    logs = Path(project_dir) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    stem = f"{now.strftime('%Y%m%d-%H%M%S')}-{record['module']}"
    path, n = logs / f"{stem}.md", 1
    while path.exists():
        n += 1
        path = logs / f"{stem}-{n}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
