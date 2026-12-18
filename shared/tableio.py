"""Чтение таблиц CSV так, чтобы файл из Excel не ломал работу."""
import csv
import io
from pathlib import Path
from typing import Dict, List


class TableError(Exception):
    """Ожидаемая ошибка чтения таблицы. Текст показывается читателю как есть."""


def read_rows(path: Path) -> List[Dict[str, str]]:
    """Читает CSV в список словарей. Понимает BOM и разделитель «;»."""
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError:
        raise TableError(f"Не найден файл {path.name} (искали здесь: {path}).")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise TableError(f"Файл {path.name} не в кодировке UTF-8. Сохраните его как CSV UTF-8 и повторите.")
    first_line = text.split("\n", 1)[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    rows = []
    for row in reader:
        if None in row:
            raise TableError(
                f"В файле {path.name} в строке {reader.line_num} больше значений, чем колонок в заголовке. "
                f"Проверьте разделители в этой строке: в одной ячейке несколько меток пишутся через «;» "
                f"только если разделитель колонок запятая, иначе ячейку нужно взять в кавычки."
            )
        rows.append({(k or "").strip(): (v or "") for k, v in row.items()})
    return rows
