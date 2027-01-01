import contextlib
import datetime
import io
import json
import random
import unittest

from cron_explainer import CronSyntaxError, POSIXCronEngine, explain_cron
from cron_explainer.cli import main as cli_main


def brute_force(schedule, start, count):
    """Reference implementation: test every minute of every matching day."""
    out = []
    curr = start.replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)
    limit = curr + datetime.timedelta(days=366 * 2)
    while len(out) < count and curr < limit:
        cron_dow = (curr.weekday() + 1) % 7
        dom = curr.day in schedule.days_of_month
        dow = cron_dow in schedule.days_of_week
        if not schedule.is_dom_wildcard and not schedule.is_dow_wildcard:
            day_ok = dom or dow
        else:
            day_ok = dom and dow
        if not (day_ok and curr.month in schedule.months):
            curr = curr.replace(hour=0, minute=0) + datetime.timedelta(days=1)
            continue
        if curr.hour in schedule.hours and curr.minute in schedule.minutes:
            out.append(curr)
        curr += datetime.timedelta(minutes=1)
    return out


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli_main(argv)
    return code, out.getvalue(), err.getvalue()


class TestDescriptions(unittest.TestCase):
    def test_readme_examples(self):
        self.assertEqual(
            explain_cron("*/15 9-17 * * 1-5"),
            "Runs every 15 minutes, from hour 9 through 17, on every day-of-month, "
            "in every month, and from day-of-week 1 through 5.")
        self.assertEqual(
            explain_cron("0 0 1 * *"),
            "Runs at minute 0, at hour 0, on day-of-month 1, in every month, "
            "and on every day-of-week.")

    def test_lists_steps_and_union_note(self):
        text = explain_cron("0,30 */2 1,15 * MON")
        self.assertIn("at minutes 0 and 30", text)
        self.assertIn("every 2 hours", text)
        self.assertIn("on days-of-month 1 and 15", text)
        self.assertIn("either day condition is enough", text)

    def test_special_strings(self):
        self.assertEqual(explain_cron("@daily"), explain_cron("0 0 * * *"))
        self.assertEqual(explain_cron("@MIDNIGHT"), explain_cron("0 0 * * *"))
        self.assertEqual(explain_cron("@hourly"), explain_cron("0 * * * *"))
        self.assertEqual(explain_cron("@annually"), explain_cron("@yearly"))
        self.assertEqual(explain_cron("@reboot"), "Runs once at system startup.")


class TestParsing(unittest.TestCase):
    def test_special_string_expansion(self):
        expected = {
            "@yearly": ({0}, {0}, {1}, {1}, set(range(7))),
            "@monthly": ({0}, {0}, {1}, set(range(1, 13)), set(range(7))),
            "@weekly": ({0}, {0}, set(range(1, 32)), set(range(1, 13)), {0}),
            "@hourly": ({0}, set(range(24)), set(range(1, 32)), set(range(1, 13)), set(range(7))),
        }
        for expr, sets in expected.items():
            s = POSIXCronEngine.parse(expr)
            self.assertEqual((s.minutes, s.hours, s.days_of_month, s.months, s.days_of_week), sets)
            self.assertEqual(s.special, expr)

    def test_reboot_has_no_occurrences(self):
        s = POSIXCronEngine.parse("@reboot")
        self.assertTrue(s.is_reboot)
        with self.assertRaises(ValueError):
            POSIXCronEngine.next_occurrences(s, datetime.datetime(2026, 1, 1))

    def test_names_are_whole_tokens_and_case_insensitive(self):
        s = POSIXCronEngine.parse("0 0 * jan-mar,Dec Mon-Fri")
        self.assertEqual(s.months, {1, 2, 3, 12})
        self.assertEqual(s.days_of_week, {1, 2, 3, 4, 5})
        with self.assertRaises(CronSyntaxError):
            POSIXCronEngine.parse("0 0 * * MONDAY")
        with self.assertRaises(CronSyntaxError):
            POSIXCronEngine.parse("0 0 * JAN *".replace("JAN", "MON"))  # weekday name in month field

    def test_sunday_as_seven(self):
        self.assertEqual(POSIXCronEngine.parse("0 0 * * 7").days_of_week, {0})
        self.assertEqual(POSIXCronEngine.parse("0 0 * * 5-7").days_of_week, {5, 6, 0})
        self.assertEqual(POSIXCronEngine.parse("0 0 * * 7-7").days_of_week, {0})
        self.assertEqual(POSIXCronEngine.parse("0 0 * * 0-7").days_of_week, set(range(7)))

    def test_start_with_step(self):
        self.assertEqual(POSIXCronEngine.parse("5/20 * * * *").minutes, {5, 25, 45})
        self.assertEqual(POSIXCronEngine.parse("10-30/10 * * * *").minutes, {10, 20, 30})

    def test_legacy_parse_field_signature(self):
        self.assertEqual(POSIXCronEngine._parse_field("*/20", 0, 59), {0, 20, 40})
        self.assertEqual(POSIXCronEngine._parse_field("FEB", 1, 12, POSIXCronEngine.MONTH_MAP), {2})

    def test_hostile_and_malformed_inputs(self):
        bad = [
            "", "* * * *", "* * * * * *", "60 * * * *", "* 24 * * *", "* * 0 * *",
            "* * 32 * *", "* * * 13 *", "* * * * 8", "*/0 * * * *", "*/61 * * * *",
            "5-1 * * * *", "1-2-3 * * * *", "1,,2 * * * *", ",1 * * * *", "-1 * * * *",
            "*/ * * * *", "1/2/3 * * * *", "a * * * *", "١ * * * *", "1.5 * * * *",
            "99999999999999999999 * * * *", "*/99999999999999 * * * *", "@never",
            "@", "0 0 * * SUNDAY", "0 0 * * 8-9", "* " * 600,
        ]
        for expr in bad:
            with self.subTest(expr=expr[:40]):
                with self.assertRaises(CronSyntaxError):
                    POSIXCronEngine.parse(expr)
        self.assertTrue(issubclass(CronSyntaxError, ValueError))

    def test_non_string_rejected(self):
        with self.assertRaises(CronSyntaxError):
            POSIXCronEngine.parse(None)


class TestUnevenSteps(unittest.TestCase):
    def test_steps_that_restart(self):
        self.assertIn("every 45 minutes from minute 0 of each hour,", explain_cron("*/45 * * * *"))
        self.assertIn("every 5 hours from hour 0 of each day,", explain_cron("0 */5 * * *"))
        self.assertIn("Runs every 15 minutes, every 6 hours,", explain_cron("*/15 */6 * * *"))


class TestRecurrence(unittest.TestCase):
    def test_impossible_schedule_raises_instead_of_looping(self):
        s = POSIXCronEngine.parse("0 0 30 2 *")
        with self.assertRaisesRegex(CronSyntaxError, "never fires"):
            POSIXCronEngine.next_occurrences(s, datetime.datetime(2026, 1, 1), count=1)
        s = POSIXCronEngine.parse("0 0 31 4,6,9,11 *")
        with self.assertRaises(CronSyntaxError):
            POSIXCronEngine.next_occurrences(s, datetime.datetime(2026, 1, 1), count=1)

    def test_leap_day_skips_century_non_leap_year(self):
        s = POSIXCronEngine.parse("0 0 29 2 *")
        runs = POSIXCronEngine.next_occurrences(s, datetime.datetime(2096, 3, 1), count=1)
        self.assertEqual(runs, [datetime.datetime(2104, 2, 29)])

    def test_step_over_all_days_needs_both_day_fields(self):
        # cronie and Vixie cron: a field that starts with "*" is not "restricted".
        start = datetime.datetime(2027, 1, 1)
        runs = POSIXCronEngine.next_occurrences(POSIXCronEngine.parse("0 0 */2 * MON"), start, 4)
        self.assertEqual([(r.month, r.day) for r in runs], [(1, 11), (1, 25), (2, 1), (2, 15)])
        runs = POSIXCronEngine.next_occurrences(POSIXCronEngine.parse("0 0 13 * */5"), start, 3)
        # */5 stands for Sunday and Friday.
        thirteenths = [datetime.date(y, m, 13) for y in (2027, 2028) for m in range(1, 13)]
        self.assertEqual([r.date() for r in runs], [d for d in thirteenths if d.isoweekday() in (5, 7)][:3])
        self.assertIn("both day conditions must hold", explain_cron("0 0 */2 * MON"))
        self.assertIn("either day condition is enough", explain_cron("0 0 1 * MON"))

    def test_rare_date_is_found(self):
        # Monday February 1 or 29: up to 12 years apart around 2100.
        run = POSIXCronEngine.next_occurrences(
            POSIXCronEngine.parse("0 0 */28 2 1"), datetime.datetime(2088, 2, 2), 1)[0]
        day = datetime.date(2088, 2, 3)
        while not (day.month == 2 and day.day in (1, 29) and day.weekday() == 0):
            day += datetime.timedelta(days=1)
        self.assertEqual(run.date(), day)

    def test_end_of_the_calendar(self):
        s = POSIXCronEngine.parse("0 0 * * *")
        for start in (datetime.datetime(9999, 12, 31, 12), datetime.datetime(9999, 12, 31, 23, 59)):
            with self.assertRaisesRegex(CronSyntaxError, "year 10000"):
                POSIXCronEngine.next_occurrences(s, start, 1)

    def test_count_zero_and_negative(self):
        s = POSIXCronEngine.parse("* * * * *")
        self.assertEqual(POSIXCronEngine.next_occurrences(s, datetime.datetime(2026, 1, 1), 0), [])
        with self.assertRaises(ValueError):
            POSIXCronEngine.next_occurrences(s, datetime.datetime(2026, 1, 1), -1)

    def test_timezone_is_preserved(self):
        tz = datetime.timezone(datetime.timedelta(hours=9))
        s = POSIXCronEngine.parse("@hourly")
        runs = POSIXCronEngine.next_occurrences(s, datetime.datetime(2026, 1, 1, 10, 30, tzinfo=tz), 2)
        self.assertEqual(runs[0], datetime.datetime(2026, 1, 1, 11, 0, tzinfo=tz))
        self.assertEqual(runs[1].tzinfo, tz)

    def test_differential_against_brute_force(self):
        rng = random.Random(20261121)

        def field(lo, hi, names=None):
            choice = rng.randrange(6)
            if choice == 0:
                return "*"
            if choice == 1:
                return f"*/{rng.randint(1, max(1, (hi - lo) // 2))}"
            a = rng.randint(lo, hi)
            b = rng.randint(a, hi)
            if choice == 2:
                return f"{a}-{b}"
            if choice == 3:
                return f"{a}-{b}/{rng.randint(1, 3)}"
            if choice == 4 and names:
                return rng.choice(names)
            return ",".join(str(rng.randint(lo, hi)) for _ in range(rng.randint(1, 3)))

        for _ in range(60):
            expr = " ".join([
                field(0, 59), field(0, 23), field(1, 31),
                field(1, 12, list(POSIXCronEngine.MONTH_MAP)),
                field(0, 7, list(POSIXCronEngine.DOW_MAP)),
            ])
            sched = POSIXCronEngine.parse(expr)
            start = datetime.datetime(2026, rng.randint(1, 12), rng.randint(1, 28),
                                      rng.randint(0, 23), rng.randint(0, 59))
            expected = brute_force(sched, start, 4)
            if len(expected) < 4:
                continue
            with self.subTest(expr=expr, start=start):
                self.assertEqual(POSIXCronEngine.next_occurrences(sched, start, 4), expected)


class TestCli(unittest.TestCase):
    def test_plain_output(self):
        code, out, _ = run_cli(["0 0 1 * *"])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), explain_cron("0 0 1 * *"))

    def test_json_with_next_runs(self):
        code, out, _ = run_cli(["@weekly", "--json", "--next", "2", "--from", "2026-11-21T10:00"])
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["special"], "@weekly")
        self.assertEqual(report["normalized"], "0 0 * * 0")
        self.assertEqual(report["fields"]["day_of_week"], [0])
        self.assertEqual(report["next"], ["2026-11-22T00:00:00", "2026-11-29T00:00:00"])

    def test_invalid_expression_exit_code(self):
        code, out, err = run_cli(["61 * * * *"])
        self.assertEqual(code, 2)
        self.assertIn("out of bounds", err)
        code, out, _ = run_cli(["0 0 30 2 *", "--json", "--next", "1", "--from", "2026-01-01T00:00"])
        self.assertEqual(code, 2)
        self.assertIn("never fires", json.loads(out)["error"])

    def test_reboot_json(self):
        code, out, _ = run_cli(["@reboot", "--json", "--next", "3"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["next"], [])


if __name__ == "__main__":
    unittest.main()
