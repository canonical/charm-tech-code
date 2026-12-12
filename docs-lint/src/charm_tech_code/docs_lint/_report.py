# Copyright 2026 Canonical Ltd.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.


"""Which alerts to keep, how to print them, and what the exit status is."""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping, Sequence


@dataclasses.dataclass(frozen=True)
class Alert:
    """One Vale alert, as much of it as the report needs."""

    path: str
    line: int
    column: int
    check: str
    message: str
    severity: str


# The note printed when an error-level alert fails the check. Most false
# hits on real text are a page writing about one of the banned words, so
# say how to do that rather than leave the author to find out.
ON_PURPOSE = """\
To write about one of these words on purpose, put it in code format
(`via`), or use the starter pack's role: {vale-ignore}`via` in MyST
Markdown, or :vale-ignore:`via` in reST."""


def keep_added(alerts: Iterable[Alert], added: Mapping[str, set[int]]) -> list[Alert]:
    """Return the alerts on lines that `added` lists for their file, in order."""
    kept = [a for a in alerts if a.line in added.get(a.path, ())]
    return sorted(kept, key=lambda a: (a.path, a.line, a.column, a.check))


def format_alert(alert: Alert) -> str:
    """Return `path:line: [Rule] message`, the one-line form an editor can jump to."""
    return f'{alert.path}:{alert.line}: [{alert.check}] {alert.message}'


def _escape_data(text: str) -> str:
    return text.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')


def _escape_property(text: str) -> str:
    return _escape_data(text).replace(':', '%3A').replace(',', '%2C')


def format_annotation(alert: Alert, *, warnings_only: bool) -> str:
    """Return a GitHub Actions workflow command that annotates the alert's line.

    An error-level alert is an `error` annotation unless the check is in
    warnings-only mode, so the annotation never says the check failed when
    it did not. Everything else is a `warning`, including Vale's
    suggestions, since GitHub's `notice` is easy to miss in a diff.
    """
    kind = 'error' if alert.severity == 'error' and not warnings_only else 'warning'
    props = ','.join([
        f'file={_escape_property(alert.path)}',
        f'line={alert.line}',
        f'col={alert.column}',
        f'title={_escape_property(alert.check)}',
    ])
    return f'::{kind} {props}::{_escape_data(alert.message)}'


def exit_status(kept: Sequence[Alert], *, warnings_only: bool) -> int:
    """Return 1 when an error-level alert is kept and the check may fail, else 0."""
    if warnings_only:
        return 0
    return 1 if any(a.severity == 'error' for a in kept) else 0


def summary(kept: Sequence[Alert], *, files: int, warnings_only: bool) -> str:
    """Return the closing lines: the counts, and the note when the check fails."""
    errors = sum(1 for a in kept if a.severity == 'error')
    others = len(kept) - errors
    checked = f'{files} file' + ('' if files == 1 else 's')
    if not kept:
        return f'docs-lint: no alerts in {checked}.'
    line = f'docs-lint: {errors} error' + ('' if errors == 1 else 's')
    line += f' and {others} warning' + ('' if others == 1 else 's')
    line += f' in {checked}.'
    if errors and warnings_only:
        return line + ' Warnings-only mode, so the errors do not fail the check.'
    if errors:
        return line + '\n\n' + ON_PURPOSE
    return line
