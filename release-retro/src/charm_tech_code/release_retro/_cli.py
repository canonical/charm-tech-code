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
"""The console script.

Run it on a release pull request once it is merged (or whenever, to see how
it is going), and it prints the report as Markdown. Everything it reads is
public, so a token with no scopes is enough.
"""

from __future__ import annotations

import argparse
import collections
import datetime
import pathlib
import sys
from collections.abc import Sequence

from . import _changes, _ci, _discussion, _github, _notes, _report

_BRANCH_PREFIX = 'release-prep-'


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='release-retro',
        description=(
            'Report what people changed in a release pull request: the notes and '
            'changelog as drafted against as merged, what reviewers said, and the '
            'checks that failed on the release branch.'
        ),
    )
    parser.add_argument('--repo', required=True, metavar='OWNER/NAME')
    parser.add_argument('--pr', required=True, type=int, metavar='N')
    parser.add_argument(
        '--output',
        default=None,
        metavar='PATH',
        help='Where to write the report. Standard output by default.',
    )
    parser.add_argument(
        '--history-since',
        type=datetime.date.fromisoformat,
        default=None,
        metavar='YYYY-MM-DD',
        help=(
            'Also count how often each failed test has failed on any branch, in '
            'any workflow, since this date, and list other tests that keep '
            'failing. Slow: it reads the log of every failed job in that time.'
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    report = _report.render(gather(args.repo, args.pr, args.history_since))
    if args.output is None:
        sys.stdout.write(report)
    else:
        pathlib.Path(args.output).write_text(report)
    return 0


def gather(repo: str, number: int, history_since: datetime.date | None = None) -> _report.Retro:
    """Read everything the report needs from GitHub."""
    pr = _github.api(f'repos/{repo}/pulls/{number}')
    branch = pr['head']['ref']
    version = branch.removeprefix(_BRANCH_PREFIX)
    final_body = pr['body'] or ''
    draft_body = _first_body(repo, number) or final_body

    commits = _github.api(f'repos/{repo}/pulls/{number}/commits', paginate=True)
    edits: list[_changes.LineEdit] = []
    if len(commits) > 1:
        compare = _github.api(f'repos/{repo}/compare/{commits[0]["sha"]}...{commits[-1]["sha"]}')
        for changed in compare.get('files', []):
            if changed['filename'].endswith('CHANGES.md') and 'patch' in changed:
                edits.extend(_changes.from_patch(changed['patch']))

    comments = _github.api(f'repos/{repo}/issues/{number}/comments', paginate=True)
    reviews = _github.api(f'repos/{repo}/pulls/{number}/reviews', paginate=True)
    inline = _github.api(f'repos/{repo}/pulls/{number}/comments', paginate=True)
    remarks, suggestions = _discussion.remarks(comments, reviews, inline)

    final_notes = _notes.between_markers(final_body, 'notes')
    release_url, release_has_notes = _release(repo, version, final_notes)

    # Reading the logs is the slow part, so it's after what else can fail.
    failures = _ci.failures(repo, f'branch={branch}')
    tests = {test for failure in failures for test in failure.tests}

    history = None
    incomplete: list[datetime.date] = []
    if history_since is not None:
        history, incomplete = _history(repo, history_since)
        tests.update(_report.repeat_failures(history, exclude=tests))
    issues = _ci.open_issues(repo, [_ci.test_name(test) for test in tests])

    return _report.Retro(
        repo=repo,
        number=number,
        url=pr['html_url'],
        version=version,
        draft_title=_notes.between_markers(draft_body, 'title'),
        final_title=_notes.between_markers(final_body, 'title'),
        draft_notes=_notes.between_markers(draft_body, 'notes'),
        final_notes=final_notes,
        release_url=release_url,
        release_has_notes=release_has_notes,
        changelog=edits,
        remarks=remarks,
        suggestions=suggestions,
        bot_reports=_discussion.bot_reports(comments),
        failures=failures,
        issues=issues,
        history=history,
        history_since=None if history_since is None else str(history_since),
        history_incomplete=[str(day) for day in incomplete],
    )


def _first_body(repo: str, number: int) -> str | None:
    """Return the description as it was first written, or None if it was never edited."""
    owner, name = repo.split('/')
    query = """
        query($owner: String!, $name: String!, $number: Int!) {
          repository(owner: $owner, name: $name) {
            pullRequest(number: $number) {
              userContentEdits(last: 1) { nodes { diff } }
            }
          }
        }
    """
    data = _github.graphql(query, owner=owner, name=name, number=number)
    nodes = data['repository']['pullRequest']['userContentEdits']['nodes']
    if not nodes:
        return None
    # GitHub lists the newest edit first, so this is the oldest one. Each edit
    # holds the whole description as of that edit, and the oldest one is the
    # description the workflow opened the pull request with.
    return nodes[0]['diff']


def _release(repo: str, version: str, notes: str | None) -> tuple[str | None, bool | None]:
    """Return the published release's link, and whether it has the notes as merged."""
    for tag in (version, f'v{version}'):
        try:
            release = _github.api(f'repos/{repo}/releases/tags/{tag}')
        except RuntimeError as error:
            if 'HTTP 404' not in str(error):
                raise
            continue
        if notes is None:
            return release['html_url'], None
        return release['html_url'], ' '.join(notes.split()) in ' '.join(
            (release['body'] or '').split()
        )
    return None, None


def _history(
    repo: str, since: datetime.date
) -> tuple[dict[str, list[_ci.Failure]], list[datetime.date]]:
    """Return where each test has failed since a date, across every branch and workflow.

    The second value is the days that may be incomplete.
    """
    # GitHub's dates are in UTC.
    today = datetime.datetime.now(datetime.timezone.utc).date()
    failures, incomplete = _ci.failures_between(repo, since, today)
    seen: dict[str, list[_ci.Failure]] = collections.defaultdict(list)
    for failure in failures:
        for test in failure.tests:
            seen[test].append(failure)
    return seen, incomplete
