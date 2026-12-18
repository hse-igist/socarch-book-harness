"""После завершения урока: новый регион или сопоставление двух официальных рядов.

Происхождение: практикум авторов раздела 2.3 (Илья Яськов, Андрей Шевченко), перенесён при приёмке 16.12.2026.
"""
import argparse
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sys
from urllib.parse import urlsplit

from common import ROUTE, Error, dump, lesson, load, main, relative, stage, table
import audit
import jobs

COLUMNS = ["portal", "owner", "url", "updated", "territory", "year", "indicator", "unit", "value"]


def align(path):
    if not path.is_file() or path.stat().st_size > 1000000:
        raise Error("Выберите небольшой CSV с двумя подготовленными рядами.")
    pairs = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        first = handle.readline()
        handle.seek(0)
        data = csv.DictReader(handle, delimiter=";" if ";" in first else ",")
        if set(data.fieldnames or []) != set(COLUMNS):
            raise Error("Нужны столбцы " + ", ".join(COLUMNS) + ".")
        for line, item in enumerate(data,2):
            if None in item or any(not str(item[k] or "").strip() for k in COLUMNS):
                raise Error(f"Строка {line}. Заполните все поля, не заменяйте пропуски нулями.")
            values = {k:v.strip() for k,v in item.items()}
            url = urlsplit(values["url"])
            if url.scheme not in ("https","http") or not url.hostname or url.username or url.password:
                raise Error(f"Строка {line}. Дайте публичную ссылку на источник без пароля.")
            try:
                when = date.fromisoformat(values["updated"])
                year = int(values["year"])
                number = Decimal(values["value"].replace(",",".").replace(" ",""))
            except (ValueError,InvalidOperation) as exc:
                raise Error(f"Строка {line}. Проверьте год, дату обновления и значение.") from exc
            if (not 1900 <= year <= date.today().year or when > date.today()
                    or not number.is_finite() or abs(number)>10**18 or number.as_tuple().exponent < -10):
                raise Error(f"Строка {line}. Проверьте дату, год наблюдения и число.")
            series = pairs.setdefault(values["portal"],{})
            if year in series:
                raise Error("Для одного портала и года нужны ровно одно наблюдение и одна версия.")
            if series and any(values[k] != next(iter(series.values()))[k] for k in (
                    "indicator","unit","territory","owner")):
                raise Error("Внутри ряда меняются показатель, единица, владелец или территория.")
            series[year] = {**values, "value":str(number)}
    if len(pairs) != 2:
        raise Error("Выберите два разных портала и по одному показателю с каждого.")
    left, right = pairs.values()
    a, b = (next(iter(x.values())) for x in (left,right))
    if a["territory"] != b["territory"]:
        raise Error("Сверьте территорию. В двух рядах указаны разные названия.")
    if {x["url"] for x in left.values()} & {x["url"] for x in right.values()}:
        raise Error("Среди источников двух рядов повторяется одна и та же ссылка.")
    years = sorted(set(left)&set(right))
    if len(years)<3:
        raise Error("Для сопоставления нужны не менее трех общих лет наблюдения.")
    rows = [{"year":y,"a":left[y]["value"],"b":right[y]["value"],
             "updated_a":left[y]["updated"],"updated_b":right[y]["updated"],
             "url_a":left[y]["url"], "url_b":right[y]["url"]} for y in years]
    def info(series, first):
        change = Decimal(series[years[-1]]["value"]) - Decimal(series[years[0]]["value"])
        return {**{k:first[k] for k in ("portal","owner","indicator","unit")},
                "other_years":sorted(set(series)-set(years)),"change_in_own_units":str(change)}
    return rows, {"territory":a["territory"], "years":years, "a":info(left,a), "b":info(right,b),
                  "source_sha256":jobs.digest(path), "source_file":path.name,
                  "scope":"Проверены заполнение полей, годы и подписи. Содержание источников сверяет исследователь."}


def run(study, args):
    if lesson.status(study.db, ROUTE)["state"] != "finished":
        raise Error("Перейдите к своей задаче после четырех шагов урока.")
    if args.action == "compare":
        if not args.input:
            raise Error("Укажите заполненную таблицу через --input.")
        rows, summary = align(args.input)
        with stage(study.folder/"reports"/"comparison") as (work,final):
            table(work/"paired.csv",rows,list(rows[0]))
            dump(work/"summary.json",summary)
            (work/"input.csv").write_bytes(args.input.read_bytes())
        return {"summary":summary, "table":relative(final/"paired.csv"), "rows":rows[:10]}
    if not args.region:
        raise Error("Выберите регион из справочника и укажите его код.")
    params = jobs.parameters(args.region,args.limit)
    page = jobs.obtain(study,params,"live")
    with stage(study.folder/"reports"/"project") as (work,final):
        folder = work/"pages"/"00001"
        folder.mkdir(parents=True)
        jobs.write_page(folder,params,page)
        files = {k:folder/v for k,v in jobs.PAGE_FILES.items()}
        summary = audit.collect(study,files,work,None if args.all else 2)
    # Последующий модуль просматривает exports, но не внутренние отчеты и оригиналы.
    with stage(study.folder/"exports","jobs-") as (work,export):
        source = load(final/"export"/"source.json")
        source["page_log"] = (Path("../..") / final.relative_to(study.folder) / "pages.json").as_posix()
        dump(work/"source.json",source)
        (work/"headlines.csv").write_bytes((final/"export"/"headlines.csv").read_bytes())
    return {"summary":summary,"folder":relative(final),"journal":relative(final/"pages.json"),
            "headlines":relative(export/"headlines.csv")}


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("jobs","compare"))
    cli.add_argument("--region")
    cli.add_argument("--limit",type=int,default=100)
    cli.add_argument("--all",action="store_true")
    cli.add_argument("--input",type=Path)
    sys.exit(main(cli,run))
