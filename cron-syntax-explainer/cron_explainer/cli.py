import argparse
import datetime
import json
import sys

from .explainer import CronSyntaxError, POSIXCronEngine, explain_cron


def _parse_start(text):
    try:
        return datetime.datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid ISO 8601 timestamp: {text!r}")


def _non_negative(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid count: {text!r}")
    if not 0 <= value <= 10_000:
        raise argparse.ArgumentTypeError("count must be between 0 and 10000")
    return value


def build_report(expression, next_count, start):
    schedule = POSIXCronEngine.parse(expression)
    report = {
        "expression": expression,
        "special": schedule.special,
        "description": explain_cron(expression),
    }
    if schedule.is_reboot:
        report["fields"] = None
        report["next"] = []
        return report
    report["normalized"] = " ".join(schedule.fields)
    report["fields"] = {
        "minute": sorted(schedule.minutes),
        "hour": sorted(schedule.hours),
        "day_of_month": sorted(schedule.days_of_month),
        "month": sorted(schedule.months),
        "day_of_week": sorted(schedule.days_of_week),
    }
    runs = POSIXCronEngine.next_occurrences(schedule, start, count=next_count) if next_count else []
    report["next"] = [r.isoformat() for r in runs]
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="cron-explain",
        description="Explain a cron expression in English and predict its next runs.",
    )
    parser.add_argument("cron_expr", help="5-field cron string or special string such as @daily")
    parser.add_argument("--next", type=_non_negative, default=0, metavar="N",
                        help="also list the next N run times")
    parser.add_argument("--from", dest="start", type=_parse_start, metavar="ISO",
                        help="start time for --next (default: now, local time)")
    parser.add_argument("--json", action="store_true", help="print a JSON report")
    args = parser.parse_args(argv)

    start = args.start or datetime.datetime.now().replace(second=0, microsecond=0)
    try:
        report = build_report(args.cron_expr, args.next, start)
    except CronSyntaxError as exc:
        if args.json:
            print(json.dumps({"expression": args.cron_expr, "error": str(exc)}))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(report["description"])
        for run in report["next"]:
            print(f"  {run}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
