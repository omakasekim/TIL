# cron-syntax-explainer

Translates standard UNIX cron expressions into plain English human descriptions.

## Overview

UNIX cron syntax (e.g., `*/15 9-17 * * 1-5`) is compact but prone to misinterpretation by developers and operations teams. `cron-syntax-explainer` decomposes 5-field cron strings and translates them into unambiguous English sentences.

## Features

- 5-Field Parsing: Decomposes minute, hour, day-of-month, month, and day-of-week fields.
- Step Values: Explains step intervals (e.g., `*/10` -> `every 10 minutes`, and `*/45` -> `every 45 minutes from minute 0 of each hour`, as it runs at minutes 0 and 45).
- Ranges and Lists: Accurately articulates ranges (`9-17` -> `from hour 9 through 17`) and comma-separated lists.
- Names and Sunday as 7: Month (`JAN`-`DEC`) and weekday (`SUN`-`SAT`) names in any case, including inside ranges; `7` means Sunday in values and ranges (`5-7`).
- Special Strings: `@yearly`, `@annually`, `@monthly`, `@weekly`, `@daily`, `@midnight`, `@hourly` and `@reboot`.
- Next Run Prediction: Lists upcoming run times using the POSIX rule that a restricted day-of-month and a restricted day-of-week match if either matches. As in Vixie cron and cronie, a day field that starts with `*`, such as `*/2`, does not count as restricted: `0 0 */2 * MON` runs on Mondays with an odd date. Schedules that can never fire (such as `0 0 30 2 *`) are reported instead of looping forever.
- Strict Validation: Out-of-range values, reversed ranges, zero or oversized steps, empty list elements, non-ASCII digits and expressions over 1024 characters raise `CronSyntaxError` (a `ValueError` subclass).
- Zero Dependencies: Pure Python standard library implementation.

## Installation

```bash
git clone https://gitlab.com/jk9576/cron-syntax-explainer.git
cd cron-syntax-explainer
pip install -e .
```

## CLI Usage

```bash
cron-explain "*/15 9-17 * * 1-5"
```

Output:

```
Runs every 15 minutes, from hour 9 through 17, on every day-of-month, in every month, and from day-of-week 1 through 5.
```

### Next run times and JSON

```bash
cron-explain "@weekly" --next 3 --from 2026-11-21T10:00
```

```
Runs at minute 0, at hour 0, on every day-of-month, in every month, and on day-of-week 0.
  2026-11-22T00:00:00
  2026-11-29T00:00:00
  2026-12-06T00:00:00
```

```bash
cron-explain "0,30 */2 1,15 JAN-MAR/2 mon-fri" --json --next 2 --from 2026-01-01T00:00
```

prints a JSON object with `expression`, `special`, `description`, `normalized`, the expanded `fields` (`minute`, `hour`, `day_of_month`, `month`, `day_of_week`) and the `next` run times in ISO 8601. Without `--from`, the current local time is used.

Invalid expressions print `error: ...` to stderr (or `{"error": ...}` with `--json`) and exit with status 2:

```bash
cron-explain "0 0 30 2 *" --next 1
# error: schedule '0 0 30 2 *' never fires
```

The same commands work as `python3 -m cron_explainer.cli ...` from the project directory.

## Python API Usage

```python
from cron_explainer.explainer import explain_cron

description = explain_cron("0 0 1 * *")
print(description)  # "Runs at minute 0, at hour 0, on day-of-month 1, in every month, and on every day-of-week."

import datetime
from cron_explainer import POSIXCronEngine

schedule = POSIXCronEngine.parse("@monthly")
print(POSIXCronEngine.next_occurrences(schedule, datetime.datetime(2026, 1, 15), count=2))
# [datetime.datetime(2026, 2, 1, 0, 0), datetime.datetime(2026, 3, 1, 0, 0)]
```

## Running Tests

```bash
python3 -W error -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
