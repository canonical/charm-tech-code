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
import re
import urllib.parse

from . import _github

# A pytest summary line.
_FAILED = re.compile(r'^(?:FAILED|ERROR) (\S+::\S+)', re.MULTILINE)

# A colour code, which pytest puts around `FAILED` when its output is coloured.
_COLOUR = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')

# The timestamp GitHub puts at the start of every log line.
_TIMESTAMP = re.compile(r'^\d{4}-\d\d-\d\dT\S+Z ')

# How much of an error line to quote.
_REASON_LENGTH = 200


@dataclasses.dataclass(frozen=True)
class Failure:
    """A job that failed in one attempt of one run.

    `recovered` is true when a later attempt of the same run passed, which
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
    `branch=release-prep-3.11.0` or `created=>=2026-12-09`.
    """
    runs = _github.api(f'repos/{repo}/actions/runs?{query}&per_page=100', paginate=True)
    found: list[Failure] = []
    for run in runs.get('workflow_runs', []):
        last = run['run_attempt']
        for attempt in range(1, last + 1):
            # The last attempt only matters if it failed: an earlier attempt
            # is only there because someone retried it.
            if attempt == last and run['conclusion'] != 'failure':
                continue
            found.extend(_failed_jobs(repo, run, attempt))
    return found


def _failed_jobs(repo: str, run: dict, attempt: int) -> list[Failure]:
    jobs = _github.api(
        f'repos/{repo}/actions/runs/{run["id"]}/attempts/{attempt}/jobs', paginate=True
    )
    recovered = attempt < run['run_attempt'] and run['conclusion'] == 'success'
    found: list[Failure] = []
    for job in jobs.get('jobs', []):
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
                recovered=recovered,
                reason='' if tests else failure_reason(log),
                log_error=log_error,
            )
        )
    return found


def open_issues(repo: str, name: str) -> list[tuple[int, str]]:
    """Return the open issues that mention a test by name."""
    query = urllib.parse.quote(f'repo:{repo} is:issue is:open "{name}"')
    result = _github.api(f'search/issues?q={query}')
    return [(item['number'], item['title']) for item in result.get('items', [])]
