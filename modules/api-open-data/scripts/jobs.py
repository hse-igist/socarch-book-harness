"""Единственная точка сетевого доступа. Получение одной страницы региональных вакансий.

Происхождение: практикум авторов раздела 2.3 (Илья Яськов, Андрей Шевченко), перенесён при приёмке 16.12.2026.
"""
import json
import math
import re
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from common import Error, SEED, digest, dump, lesson, load, table

BASE = "https://opendata.trudvsem.ru/api/v1/vacancies"
DOC = BASE + "/application.wadl"
TERMS = "https://mintrans.gov.ru/opendata/terms"
YAR = "7600000000000"
NAME = "Единая цифровая платформа «Работа России», Роструд"
DEMO = "Условный набор «Учебная область»"
LIMITS = (10, 20, 30, 50, 100)
MAX_BYTES = 1000000
FIELDS = ["page", "row", "id", "created", "modified", "region", "municipality", "job", "sector",
          "employment", "schedule", "places", "salary", "salary_min", "salary_max", "currency"]
PAGE_FILES = {"raw": "response.json", "table": "table.csv", "source": "source.json"}


class SourceError(Error):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def parameters(region, limit, offset=0):
    if not re.fullmatch("[0-9]{13}", region) or int(region) == 0:
        raise Error("Укажите 13 цифр кода региона из справочника портала.")
    if limit not in LIMITS or offset < 0:
        raise Error("Для страницы выберите 10, 20, 30, 50 или 100 записей.")
    return {"region": region, "limit": limit, "offset": offset}


def address(params):
    return BASE + "/region/{region}?offset={offset}&limit={limit}".format(**params)


def request(url):
    req = Request(url, headers={"Accept": "application/json", "User-Agent": "OpenDataPracticum/1.0"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=35) as result:
            kind = result.headers.get("Content-Type", "")
            if result.status != 200 or "application/json" not in kind.lower():
                raise SourceError("Источник вернул страницу другого формата вместо JSON.")
            raw = result.read(MAX_BYTES + 1)
            info = {"response_url": result.geturl(), "retrieved_at_utc": lesson.utc_now(),
                    "http_status": result.status, "content_type": kind}
    except HTTPError as exc:
        raise SourceError(f"Ответ сервиса имеет код {exc.code}.") from exc
    except (HTTPException, URLError, OSError) as exc:
        raise SourceError("Не удалось дождаться ответа или установить защищенное соединение с порталом.") from exc
    if len(raw) > MAX_BYTES:
        raise SourceError("Страница больше 1 МБ. Уменьшите число строк в запросе.")
    return raw, info


def example(study, params):
    path = study.folder / "jobs.json"
    original = SEED / "jobs.json"
    if not path.is_file() or digest(path) != digest(original):
        raise Error("Не найдены исходные учебные записи. Сверьте jobs.json с примером из поставки.")
    items = load(path)
    limit = params["limit"]
    start = params["offset"] * limit
    data = {"status": "200", "data_kind": "synthetic-local",
            "meta": {"total": len(items), "limit": limit},
            "results": {"vacancies": items[start:start+limit]}}
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    return raw, {"response_url": None, "retrieved_at_utc": None, "http_status": None,
                 "content_type": "application/json; charset=utf-8", "local_file": "jobs.json",
                 "local_sha256": digest(path)}


def short(value, size=160):
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ""
    text = " ".join(str(value).split())
    text = re.sub(r"\S+@\S+|(?:\+?\d[\s().-]*){10,}", "[скрыто]", text)
    return text[:size]


def scalar(value):
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        return value
    if isinstance(value, str) and len(value) < 32:
        return value.strip()
    return None


def decode(raw, params, demo):
    """В рабочую таблицу переносим только перечисленные здесь поля."""
    try:
        body = json.loads(raw)
        if str(body.get("status")) != "200":
            raise SourceError("Сервис сообщил об ошибке вместо выдачи вакансий.")
        meta = body["meta"]
        total, limit = meta["total"], meta["limit"]
        entries = body["results"]["vacancies"]
        if (type(total) is not int or total < 0 or limit != params["limit"]
                or not isinstance(entries, list) or len(entries) > limit):
            raise SourceError("Проверьте размер страницы и общий счетчик в ответе API.")
        extracted = []
        for number, wrapper in enumerate(entries, 1):
            value = wrapper["vacancy"]
            region = value["region"]
            code = str(region["region_code"])
            if code != ("DEMO" if demo else params["region"]):
                raise SourceError("В ответе другой регион. Выгрузка остановлена.")
            key = str(value.get("id") or "").strip()
            if not re.fullmatch("[0-9a-zA-Z_.-]{1,96}", key):
                raise SourceError("У одной из вакансий отсутствует допустимый номер. Проверьте источник.")
            category = value.get("category") or {}
            municipal = value.get("municipality")
            if isinstance(municipal, dict):
                municipal = municipal.get("name")
            extracted.append({
                "page": params["offset"] + 1, "row": number, "id": key,
                "created": short(value.get("creation-date"), 30), "modified": short(value.get("date_modify"), 30),
                "region": short(region.get("name")), "municipality": short(municipal),
                "job": short(value.get("job-name")), "sector": short(category.get("specialisation")),
                "employment": short(value.get("employment")), "schedule": short(value.get("schedule")),
                "places": scalar(value.get("work_places")), "salary": short(value.get("salary"), 75),
                "salary_min": scalar(value.get("salary_min")), "salary_max": scalar(value.get("salary_max")),
                "currency": short(value.get("currency"), 30)})
        return total, extracted
    except SourceError:
        raise
    except (ValueError, KeyError, AttributeError, TypeError, RecursionError) as exc:
        raise SourceError("Ответ не содержит ожидаемых полей вакансий. Проверьте формат источника.") from exc


def employers(raw):
    """Номер вакансии -> обозначение работодателя для подсчёта. Дополнение редакции.

    Обозначение не выводится и не сохраняется: среди работодателей есть предприниматели, а это имена людей.
    """
    found = {}
    for wrapper in json.loads(raw)["results"]["vacancies"]:
        value = wrapper["vacancy"]
        company = value.get("company")
        company = company if isinstance(company, dict) else {}
        mark = next((str(company[k]).strip() for k in ("inn", "ogrn", "companycode", "name")
                     if str(company.get(k) or "").strip()), None)
        found[str(value.get("id") or "").strip()] = mark
    return found


def obtain(study, params, mode, reason=None):
    if mode in ("auto", "live"):
        try:
            raw, info = request(address(params))
            total, rows = decode(raw, params, False)
            if not rows and not params["offset"]:
                raise SourceError("Для этого региона источник не вернул вакансий.")
            return "live", raw, info, total, rows, None
        except SourceError as exc:
            if mode == "live":
                raise
            reason = str(exc)
    raw, info = example(study, params)
    total, rows = decode(raw, params, True)
    return "seed", raw, info, total, rows, reason


def write_page(folder, params, page):
    mode, raw, info, total, rows, failure = page
    demo = mode == "seed"
    (folder / PAGE_FILES["raw"]).write_bytes(raw)
    table(folder / PAGE_FILES["table"], rows, FIELDS)
    details = {
        "source": DEMO if demo else NAME, "documentation": DOC,
        "data_page": None if demo else BASE + "/region/" + params["region"],
        "terms": None if demo else TERMS,
        "terms_note": ("Вымышленный материал. Сохраните пометку об условном происхождении. См. source-note.md."
                       if demo else "Укажите площадку, дату и ссылку. В таблице изменено представление полей. "
                       "Контакты не включены. Ссылка на типовые условия. Перед публикацией сверьте правила поставщика."),
        "parameters": params, "requested_url": address(params) if not demo else None,
        "example_url": address(params) if demo else None,
        "mode": mode, "data_kind": "synthetic-local" if demo else "live",
        "snapshot_file": None, "live_failure": failure, **info,
        "raw_file": PAGE_FILES["raw"], "raw_sha256": digest(folder / PAGE_FILES["raw"]),
        "table_sha256": digest(folder / PAGE_FILES["table"]), "row_count": len(rows),
        "total": total, "prepared_at_utc": lesson.utc_now(),
    }
    dump(folder / PAGE_FILES["source"], details)
    return details


def read_page(files):
    note = load(files["source"])
    if digest(files["raw"]) != note["raw_sha256"] or digest(files["table"]) != note["table_sha256"]:
        raise Error("Файл ответа или таблицы изменен. Повторите расчет из исходных данных.")
    total, rows = decode(files["raw"].read_bytes(), note["parameters"], note["mode"] == "seed")
    return note, total, rows


def summary(note, rows):
    return {"source": note["source"], "mode": note["mode"], "data_kind": note["data_kind"],
            "requested_url": note["requested_url"], "example_url": note["example_url"],
            "retrieved_at_utc": note["retrieved_at_utc"], "live_failure": note["live_failure"],
            "parameters": note["parameters"], "row_count": len(rows), "total": note["total"],
            "other_rows": note["total"]-len(rows),
            "share_percent": round(len(rows)*100/note["total"], 2) if note["total"] else None,
            "preview": rows[:3]}


def compare(old, new):
    a = {r["id"] for r in old}
    b = {r["id"] for r in new}
    return {"rows_delta": len(new)-len(old), "ids_in_both": len(a & b),
            "added_ids": len(b-a), "removed_ids": len(a-b),
            "example_added": next((r for r in new if r["id"] not in a), None),
            "example_removed": next((r for r in old if r["id"] not in b), None)}
