"""Два обращения к первой странице. Изменяется только ее размер.

Происхождение: практикум авторов раздела 2.3 (Илья Яськов, Андрей Шевченко), перенесён при приёмке 16.12.2026.
"""
import argparse
import sys

from common import Error, ROUTE, lesson, main, stage
import jobs


def execute(study, args):
    if args.step != "queries":
        raise Error("Два запроса предусмотрены на шаге queries.")
    step = study.active(args.step)
    params = jobs.parameters(args.region, args.limit)
    slot, mode = args.slot, args.mode
    lesson.check_run(study.db, ROUTE, args.step, slot, params, None if mode == "auto" else mode)
    prior, failure = None, None
    if slot == "revision":
        baseline = study.runs(args.step)["baseline"]
        if baseline["parameters"]["region"] != params["region"]:
            raise Error("Сохраните регион и измените только размер страницы.")
        mode = baseline["mode"]
        note, _, prior = jobs.read_page(study.check("queries"))
        failure = note["live_failure"]
    try:
        page = jobs.obtain(study, params, mode, failure)
    except jobs.SourceError as exc:
        if prior is not None:
            raise Error(str(exc) + " Повторите оба запроса в одном режиме. Не смешивайте данные.") from exc
        raise
    base = study.folder / "sources" / step["dataset"]
    if page[0] == "seed" and mode == "auto" and page[-1]:
        page[2]["requested_url"] = jobs.address(params)
    with stage(base, slot + "-") as (work, final):
        note = jobs.write_page(work, params, page)
    paths = study.register("queries", {k: final / n for k, n in jobs.PAGE_FILES.items()},
                           params, page[0], slot)
    result = jobs.summary(note, page[4])
    if prior is not None:
        result["comparison"] = jobs.compare(prior, page[4])
    return {"slot": slot, **result, "files": paths}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--step", required=True)
    cli.add_argument("--slot", required=True, choices=lesson.SLOTS)
    cli.add_argument("--mode", choices=("live", "auto", "seed"), default="auto")
    cli.add_argument("--region", default=jobs.YAR)
    cli.add_argument("--limit", type=int, required=True)
    sys.exit(main(cli, execute))
