# markdown-link-auditor

Local Markdown anchor and dead file link auditor.

## Overview

Large documentation repositories accumulate broken cross-references, missing anchor slugs, and dead relative file paths over time. `markdown-link-auditor` scans Markdown documentation trees, discovers local reference links and section anchors, and verifies their integrity.

## Features

- Local File Target Verification: Resolves relative file links (e.g., `[Guide](../guides/setup.md)`) and verifies file presence on disk.
- Header Slug Anchor Validation: Slugs Markdown headers (e.g., `# Getting Started` -> `#getting-started`), in any script and with `-1`, `-2` for repeated headers, and flags broken anchor links. Both the GitHub form (`# Q & A` -> `#q--a`) and the GitLab form (`#q-a`) are accepted, and so are `id` and `name` attributes of HTML tags.
- Link Forms: Checks inline links, images, linked images and reference definitions; text in fenced code blocks, code spans and HTML comments is ignored (indented code blocks are not recognized). External URLs are not requested.
- Recursive Directory Traversal: Audits single files or entire documentation suites.
- CI/CD Exit Codes: Returns exit code 1 if broken links are discovered, enabling automated pull request gating, and 2 if there is no Markdown file to audit.
- Link Graph: `audit_directory` also reports groups of files that link to each other in a circle and files that cannot be reached from `README.md`.
- Zero Dependencies: Uses Python standard library regular expressions and filesystem utilities.

## Installation

```bash
git clone https://gitlab.com/jk9576/markdown-link-auditor.git
cd markdown-link-auditor
pip install -e .
```

## CLI Usage

```bash
md-audit docs/
```

Sample Output:

```
docs/api.md:3 -> ../guides/auth.md (File ../guides/auth.md does not exist)
docs/index.md:3 -> #quickstart (Anchor #quickstart not found in current file)

Total broken links: 2
```

Links that start with `/` are looked up in the audited directory. The same command works as `python3 -m md_auditor.cli ...` from the project directory.

## Python API Usage

```python
from pathlib import Path
from md_auditor.auditor import MarkdownLinkAuditor

auditor = MarkdownLinkAuditor()
findings = auditor.audit_file(Path("docs/README.md"))

for item in findings:
    print(f"Line {item.line_number}: {item.target_link} - {item.reason}")
```

## Running Tests

```bash
python3 -W error -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
