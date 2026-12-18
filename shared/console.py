"""Вывод программ в UTF-8 независимо от кодировки консоли.

В консоли Windows кодировка по умолчанию не UTF-8: русский текст программ
либо не печатается вовсе, либо приходит агенту нечитаемым.
"""
import sys


def use_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
