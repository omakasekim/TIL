# git-squash-helper

Conventional commit formatter and branch squash helper.

## Overview

Feature branches often contain fragmented, messy commit histories ("fix typo", "wip", "testing"). `git-squash-helper` analyzes commit messages, infers conventional commit types (`feat`, `fix`, `docs`, `refactor`, `test`, `perf`), and formats standardized atomic commit messages for squashed pull requests.

## Features

- Conventional Commit Inference: Automatically detects whether a series of commits represents a feature, bugfix, documentation update, or refactor, from its keywords. A message that already has a prefix such as `docs:` counts for that type, and the prefix is not repeated in the result.
- Bulleted Detail Summarization: Consolidates secondary commits into structured markdown bullet points.
- Clean Branch Integration: Prepares clean summaries for `git merge --squash` or GitHub/GitLab squash-and-merge operations.
- Breaking Changes: `feat!: ...` and `BREAKING CHANGE: ...` lines become `BREAKING CHANGE:` footers, as [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/) asks.
- Zero Dependencies: Pure Python standard library implementation.

## Installation

```bash
git clone https://gitlab.com/jk9576/git-squash-helper.git
cd git-squash-helper
pip install -e .
```

## CLI Usage

```bash
git-squash "add user authentication" "fix token expiry bug" "add unit tests for login"
```

Sample Output:

```
=== Suggested Squashed Commit Message ===
feat: add user authentication

- fix token expiry bug
- add unit tests for login
```

The first message gives the title. Only the subject line of a longer message is used, plus its `BREAKING CHANGE:` line. The tool prints text and never runs Git.

## Python API Usage

```python
from git_squash.helper import CommitNode, CommitSummary, GitSquashHelper

messages = ["fix database connection pool leak", "update timeout settings"]
ctype = GitSquashHelper.infer_type_from_messages(messages)
summary = CommitSummary(
    commit_type=ctype,
    scope="db",
    description=messages[0],
    bullet_points=messages[1:],
)
print(summary.format_conventional_commit())

# With file lists, the scope comes from the folder that the files share
commits = [CommitNode("a1b2c3", "feat: add login", ["auth/login.py", "auth/models.py"])]
print(GitSquashHelper.synthesize_squash(commits).format_commit())
```

## Running Tests

```bash
python -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
