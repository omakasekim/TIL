# env-drift-checker

Environment variable drift detector for CI/CD and deployment configuration.

## Overview

When software applications evolve, new configuration keys are added to runtime `.env` files while `.env.example` templates fall out of sync. `env-drift-checker` parses environment templates and target configurations, flagging missing variables, empty values, and undocumented keys.

## Features

- Bi-directional Drift Detection: Identifies parameters present in template but absent in deployment, as well as undocumented deployment keys.
- Empty Value Warning: Flags mandatory configuration keys left blank in target environments.
- Quote and Comment Handling: Strips comments, leading/trailing whitespace, and single/double quotation marks; reads `export KEY=value` and quoted values that span several lines, such as private keys. A `#` starts a comment only after a space and outside quotes, as in a shell. Names may contain dots and dashes (`spring.port`). Files are read as UTF-8, or as UTF-16 if they start with a byte order mark.
- Type Differences: Warns when a value no longer looks like its template, such as a word where the template has a port number. Only the types are printed, never the values.
- Automated Gatekeeping: Returns exit status 1 when configurations are missing or empty. Undocumented keys and type differences are printed but do not fail the check. An unreadable file prints an error and gives exit status 2.

## Installation

```bash
git clone https://gitlab.com/jk9576/env-drift-checker.git
cd env-drift-checker
pip install -e .
```

## CLI Usage

```bash
env-drift --example .env.example --target .env
```

Sample Output:

```
Missing in target (2): DATABASE_URL, REDIS_PORT
Empty in target (1): STRIPE_PUBLIC_KEY
Undocumented in template (1): DEBUG_VERBOSE_LOGS
Type differs in target (1): SMTP_PORT (PORT -> STRING)
```

## Python API Usage

```python
from pathlib import Path
from env_drift.checker import EnvDriftChecker

report = EnvDriftChecker.compare(Path(".env.example"), Path(".env"))
if report.missing_in_target:
    print(f"Missing required configs: {report.missing_in_target}")
```

## Running Tests

```bash
python -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
