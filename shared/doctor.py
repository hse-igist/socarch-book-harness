# -*- coding: utf-8 -*-
"""Готов ли компьютер к практикуму. Ничего не устанавливает и не меняет.

Запуск из корня практикума:
    python shared/doctor.py

Программа написана так, чтобы запускаться и на старом Python: иначе она не смогла бы сказать, что он старый.
Поэтому здесь нет f-строк и аннотаций, а остальные программы практикума не подключаются.
"""
from __future__ import print_function, unicode_literals

import io
import json
import os
import sys

NEEDED = (3, 9)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARTS = ("AGENTS.md", "book.yaml", "core", "modules", "projects", "shared/lesson.py")
LONGEST_INSIDE = 150  # запас на самый длинный путь внутри практикума вместе с результатами урока
CLOUD = ("onedrive", "dropbox", "yandex.disk", "yandexdisk", "google drive", "googledrive", "icloud", "mobile documents")


def problem(what, how):
    return {"what": what, "how": how}


def check_version(version):
    if tuple(version[:2]) >= NEEDED:
        return []
    found = ".".join(str(part) for part in version[:3])
    return [problem("Найден Python " + found + ", а нужен 3.9 или новее.",
                    "Установите свежую версию: порядок в core/computer.md. Старую удалять не нужно.")]


def check_files(root):
    missing = [name for name in PARTS if not os.path.exists(os.path.join(root, *name.split("/")))]
    if not missing:
        return []
    return [problem("В папке практикума не хватает частей: " + ", ".join(missing) + ".",
                    "Скорее всего, архив распакован не целиком или открыт без распаковки. "
                    "Распакуйте его заново в обычную папку и откройте её в агенте.")]


def check_writing(root):
    folder = os.path.join(root, "projects")
    path = os.path.join(folder, "проверка-записи.tmp")
    text = "Проверка записи: ёж, «кавычки»."
    try:
        with io.open(path, "w", encoding="utf-8") as stream:
            stream.write(text)
        with io.open(path, encoding="utf-8") as stream:
            same = stream.read() == text
        os.remove(path)
    except (IOError, OSError):
        same = False
    if same:
        return []
    return [problem("В папку projects не получается записать файл.",
                    "Перенесите папку практикума туда, где можно создавать файлы, например в «Документы», и откройте её там. "
                    "Проверьте также, разрешена ли агенту запись.")]


def check_database():
    """База прогресса нужна всем урокам, полнотекстовый поиск только уроку 3.3."""
    try:
        import sqlite3
        database = sqlite3.connect(":memory:")
    except Exception:
        return [problem("В этом Python нет базы данных SQLite: в ней хранится прогресс уроков.",
                        "Установите Python с python.org: в нём она есть.")], []
    try:
        database.execute("CREATE VIRTUAL TABLE proba USING fts5(text)")
        return [], []
    except sqlite3.Error:
        return [], ["В этом Python нет полнотекстового поиска (FTS5). Не пойдёт только урок 3.3; помогает Python с python.org."]
    finally:
        database.close()


def notes_about_folder(root, windows):
    notes = []
    if windows and len(root) + LONGEST_INSIDE > 259:
        notes.append("Путь к папке длинный, Windows может не создать файлы уроков. Перенесите папку ближе к корню диска.")
    if any(name in root.lower() for name in CLOUD):
        notes.append("Папка лежит в облачном хранилище. Оно может мешать записи прогресса и отправляет ваши материалы в облако. "
                     "Лучше перенести папку на сам компьютер.")
    return notes


def examine(root=ROOT, version=None, windows=None):
    version = sys.version_info if version is None else version
    windows = os.name == "nt" if windows is None else windows
    problems = check_version(version) + check_files(root)
    if not check_files(root):
        problems += check_writing(root)
    database, notes = check_database()
    problems += database
    return {"ready": not problems, "python": ".".join(str(part) for part in version[:3]),
            "problems": problems, "notes": notes + notes_about_folder(root, windows)}


def main():
    result = examine()
    text = json.dumps(result, ensure_ascii=False, indent=2)
    stream = getattr(sys.stdout, "buffer", sys.stdout)
    stream.write((text + "\n").encode("utf-8"))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
