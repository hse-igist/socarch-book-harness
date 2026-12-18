"""Поиск раздела по названию темы, номеру параграфа или имени.

Читатель пишет «Начни практикум по теме <название параграфа>». Агент передаёт
его слова сюда и получает подходящие записи оглавления.

Запуск из корня практикума:
    python shared/topics.py "API и порталы открытых данных"
    python shared/topics.py --list        доступные темы (урок можно проходить)
"""
import json
import re
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

from shared.console import use_utf8  # noqa: E402

NO_LESSON = ("empty", "development")  # практикума нет или он в разработке
NOISE = ("начни практикум по теме", "практикум по теме", "начни практикум", "по теме", "практикум", "раздел", "параграф", "пожалуйста")


def normalize(text: str) -> str:
    text = re.sub(r"[«»\"'“”„.,:;!?()]", " ", (text or "").casefold().replace("ё", "е"))
    return re.sub(r"\s+", " ", text).strip()


def clean_query(query: str) -> str:
    text = normalize(query)
    for phrase in NOISE:
        text = re.sub(rf"(^|\s){re.escape(phrase)}(\s|$)", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _resolve(entry: Dict[str, object], by_id: Dict[str, Dict[str, object]]) -> Dict[str, object]:
    """Идёт по переадресации до действующей темы и запоминает старое название."""
    seen = set()
    current = entry
    while current.get("redirect") and current["redirect"] in by_id and current["redirect"] not in seen:
        seen.add(current["redirect"])
        current = by_id[current["redirect"]]
    if current is entry:
        return entry
    return {**current, "redirected_from": entry.get("title", "")}


def find_topic(book: List[Dict[str, object]], query: str) -> List[Dict[str, object]]:
    """Записи оглавления, подходящие под запрос. Пустой список, если не подошло ничего.

    Тема, которую переименовали или слили с другой, находится по старому названию:
    возвращается действующая запись с полем redirected_from.
    """
    raw = (query or "").strip()
    entries = [e for e in book if e.get("title")]
    by_id = {str(e.get("id", "")): e for e in book}

    def done(found):
        result, ids = [], set()
        for entry in found:
            target = _resolve(entry, by_id)
            if target.get("redirect") or target.get("id") in ids:
                continue
            ids.add(target.get("id"))
            result.append(target)
        return result

    tokens = set(re.findall(r"[a-z][a-z0-9-]*", raw.casefold()))
    matched = [e for e in entries if str(e.get("id", "")).casefold() in tokens]
    if matched:
        return done(matched)
    # «Приложение 1»: у приложений вместо номера параграфа стоит слово.
    appendix = re.search(r"приложени\w*\s+(\d+)", normalize(raw))
    if appendix:
        matched = [e for e in entries if normalize(str(e.get("section", ""))) == f"приложение {appendix.group(1)}"]
        if matched:
            return done(matched)
    number = re.search(r"\d+(\.\d+)+", raw)
    if number:
        matched = [e for e in entries if str(e.get("section")) == number.group(0)]
        if matched:
            return done(matched)
    needle = clean_query(raw)
    if not needle:
        return []
    exact = [e for e in entries if normalize(str(e["title"])) == needle]
    if exact:
        return done(exact)
    # Совпадение только по целым словам: «ИИ» не должно находить «России».
    padded = f" {needle} "
    return done([e for e in entries
                 if padded in f" {normalize(str(e['title']))} " or f" {normalize(str(e['title']))} " in padded])


def available_topics(book: List[Dict[str, object]]) -> List[Dict[str, object]]:
    """Темы, у которых уже есть урок: статус не empty и не development, не переадресация."""
    return [e for e in book if not e.get("redirect") and e.get("title") and e.get("status") not in NO_LESSON]


def main(argv: List[str]) -> int:
    use_utf8()
    if len(argv) != 1:
        print('Запуск: python shared/topics.py "<название темы>"  или  python shared/topics.py --list', file=sys.stderr)
        return 2
    from simpleyaml import parse_records
    book = parse_records((ROOT / "book.yaml").read_text(encoding="utf-8"))
    found = available_topics(book) if argv[0] == "--list" else find_topic(book, argv[0])
    print(json.dumps([{k: e.get(k, "") for k in ("section", "id", "title", "status", "redirected_from") if k in e or k != "redirected_from"} for e in found], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
