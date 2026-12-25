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
"""Tests that failed on the release branch.

A test that fails and then passes when the run is retried is flaky, and the
release is when we notice, because the release branch gets every check. Each
run's earlier attempts are kept, so the failures can be read back after the
retry has passed.
"""

from __future__ import annotations

import dataclasses
import datetime
import re
from collections.abc import Iterable

from . import _github

# A pytest summary line. A test's parameters can have spaces in them, so its
# name goes up to the ` - ` before the error message, if there is one.
_FAILED = re.compile(r'^(?:FAILED|ERROR) (\S+::.+?)(?: - |$)', re.MULTILINE)

# A colour code, which pytest puts around `FAILED` when its output is coloured.
_COLOUR = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')

# The timestamp GitHub puts at the start of every log line.
_TIMESTAMP = re.compile(r'^\d{4}-\d\d-\d\dT\S+Z ')

# The most runs GitHub returns for one query that has a date or a branch in it.
_RUN_LIMIT = 1000

# How much of an error line to quote.
_REASON_LENGTH = 200


@dataclasses.dataclass(frozen=True)
class Failure:
    """A job that failed in one attempt of one run.

    `recovered` is true when the job passed in a later attempt of the run, which
    is what makes the tests in it look flaky rather than broken. `log_error`
    says why the job's log couldn't be read, if it couldn't.
    """

    workflow: str
    branch: str
    url: str
    attempt: int
    job: str
    tests: tuple[str, ...]
    recovered: bool
    reason: str = ''
    log_error: str = ''


def _output(log: str) -> str:
    """Return what a job's steps printed, without timestamps or colour codes.

    The runner prints each step's script before running it, between
    `##[group]Run` and `##[endgroup]`. Those lines are left out, because an
    error message in the script isn't one that happened.
    """
    lines: list[str] = []
    in_script = False
    for line in log.splitlines():
        line = _TIMESTAMP.sub('', _COLOUR.sub('', line))
        if line.startswith('##[group]Run '):
            in_script = True
        elif in_script:
            in_script = not line.startswith('##[endgroup]')
        else:
            lines.append(line)
    return '\n'.join(lines)


def failed_tests(log: str) -> list[str]:
    """Return the tests pytest's short summary lists as failed, in order."""
    return list(dict.fromkeys(_FAILED.findall(_output(log))))


def failure_reason(log: str) -> str:
    """Return the last error line in a log, for a job that failed outside pytest.

    A job that never got as far as its tests, such as one whose Juju
    controller didn't bootstrap, has no pytest summary, but its last error
    line usually says what went wrong.
    """
    found = ''
    for line in _output(log).splitlines():
        line = line.strip()
        if line.startswith('##[error]Process completed'):
            continue
        if 'error' in line.lower():
            found = line
    return _shorten(found)


def _shorten(text: str) -> str:
    return text if len(text) <= _REASON_LENGTH else text[: _REASON_LENGTH - 1] + '…'


def test_name(test: str) -> str:
    """Return a test's function name, without its path or parameters."""
    return test.rsplit('::', 1)[-1].split('[', 1)[0]


def failures(repo: str, query: str) -> list[Failure]:
    """Return the failed jobs in every attempt of the runs a query finds.

    `query` is the query string for the list-runs endpoint, such as
    `branch=release-prep-3.11.0` or `created=2026-12-09`.
    """
    return _failures_in(repo, _runs(repo, query))


def failures_between(
    repo: str, first: datetime.date, last: datetime.date
) -> tuple[list[Failure], list[datetime.date]]:
    """Return the failed jobs in the runs of each day, and the days that may be incomplete.

    GitHub returns no more than the newest 1,000 runs for a query, without
    saying that there are others, and a busy repository has that many in a
    week. A day with that many runs may have had more.
    """
    found: list[Failure] = []
    incomplete: list[datetime.date] = []
    for offset in range((last - first).days + 1):
        day = first + datetime.timedelta(days=offset)
        runs = _runs(repo, f'created={day}')
        if len(runs) >= _RUN_LIMIT:
            incomplete.append(day)
        found.extend(_failures_in(repo, runs))
    return found, incomplete


def _runs(repo: str, query: str) -> list[dict]:
    result = _github.api(f'repos/{repo}/actions/runs?{query}&per_page=100', paginate=True)
    return result.get('workflow_runs', [])


def _failures_in(repo: str, runs: list[dict]) -> list[Failure]:
    found: list[Failure] = []
    for run in runs:
        last = run['run_attempt']
        if last == 1 and run['conclusion'] != 'failure':
            continue
        attempts = [_jobs(repo, run, attempt) for attempt in range(1, last + 1)]
        for attempt, jobs in enumerate(attempts, start=1):
            # The last attempt only matters if it failed: an earlier attempt
            # is only there because someone retried it.
            if attempt == last and run['conclusion'] != 'failure':
                continue
            # The run can still fail after this, if a different job does.
            passed_later = {
                job['name']
                for later in attempts[attempt:]
                for job in later
                if job['conclusion'] == 'success'
            }
            found.extend(_failed_jobs(repo, run, attempt, jobs, passed_later))
    return found


def _jobs(repo: str, run: dict, attempt: int) -> list[dict]:
    result = _github.api(
        f'repos/{repo}/actions/runs/{run["id"]}/attempts/{attempt}/jobs', paginate=True
    )
    return result.get('jobs', [])


def _failed_jobs(
    repo: str, run: dict, attempt: int, jobs: list[dict], passed_later: set[str]
) -> list[Failure]:
    found: list[Failure] = []
    for job in jobs:
        if job['conclusion'] != 'failure':
            continue
        log, log_error = '', ''
        try:
            log = _github.text(f'repos/{repo}/actions/jobs/{job["id"]}/logs')
        except RuntimeError as error:
            # Logs expire, and a job that never started has none. The report
            # gives the error, so that any other cause is noticed.
            log_error = _shorten(' '.join(str(error).split()))
        tests = tuple(failed_tests(log))
        found.append(
            Failure(
                workflow=run['name'],
                branch=run['head_branch'],
                url=f'{run["html_url"]}/attempts/{attempt}'
                if attempt < run['run_attempt']
                else run['html_url'],
                attempt=attempt,
                job=job['name'],
                tests=tests,
                recovered=job['name'] in passed_later,
                reason='' if tests else failure_reason(log),
                log_error=log_error,
            )
        )
    return found


def open_issues(repo: str, names: Iterable[str]) -> dict[str, list[tuple[int, str]]]:
    """Return the open issues that mention each test by name, in the title or description.

    This reads every open issue once, rather than searching for each name,
    because GitHub only allows 30 searches a minute.
    """
    names = sorted(set(names))
    if not names:
        return {}
    items = _github.api(f'repos/{repo}/issues?state=open&per_page=100', paginate=True)
    # GitHub lists pull requests as issues too.
    issues = [item for item in items if 'pull_request' not in item]
    found: dict[str, list[tuple[int, str]]] = {}
    for name in names:
        # One test's name can be the start of another's.
        mention = re.compile(rf'\b{re.escape(name)}\b')
        found[name] = [
            (issue['number'], issue['title'])
            for issue in issues
            if mention.search(f'{issue["title"]}\n{issue["body"] or ""}')
        ]
    return found
