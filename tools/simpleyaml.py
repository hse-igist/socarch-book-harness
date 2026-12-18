"""Разбор упрощённого YAML: плоские записи «ключ: значение» и списки вида [a, b].

Полный YAML не поддерживается намеренно: файлы практикума должны читаться
там, где есть только стандартная библиотека Python.
"""
from typing import Dict, List, Tuple


def _scalar(value: str):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        return [_scalar(v) for v in inner.split(",")] if inner else []
    return value


def parse_mapping(text: str) -> Dict[str, object]:
    """Плоское отображение. Пустые строки и строки с # пропускаются."""
    result = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"ожидалось «ключ: значение», получено: {raw!r}")
        key, value = line.split(":", 1)
        result[key.strip()] = _scalar(value)
    return result


def parse_records(text: str) -> List[Dict[str, object]]:
    """Список отображений. Каждая запись начинается со строки «- ключ: значение»."""
    records, current = [], None
    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        if raw.startswith("- "):
            if current is not None:
                records.append(parse_mapping("\n".join(current)))
            current = [raw[2:]]
        elif current is not None and raw.startswith("  "):
            current.append(raw)
        else:
            raise ValueError(f"строка вне записи: {raw!r}")
    if current is not None:
        records.append(parse_mapping("\n".join(current)))
    return records


def split_frontmatter(md: str) -> Tuple[Dict[str, object], str]:
    """Отделяет шапку между строками --- от тела файла."""
    lines = md.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise ValueError("нет шапки")
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return parse_mapping("".join(lines[1:i])), "".join(lines[i + 1:]).lstrip("\n")
    raise ValueError("нет шапки: не найдена закрывающая строка ---")
