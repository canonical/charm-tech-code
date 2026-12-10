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


"""The console script: a pull request in, a suggested reviewer out, every step explained.

This is the package's only I/O: it reads the pull request and everyone's load
through `gh`, hands them to `route`, and prints its reasons. It requests
nobody; the author does that.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence

from ._github import GhCli, GitHub, GitHubError
from ._models import PullRequest
from ._route import route
from ._table import ORG, REVIEWERS

_REF = re.compile(r'(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)#(?P<number>\d+)\Z')
_URL = re.compile(
    # A tab or comment link (`/files`, `#issuecomment-...`) is fine too.
    r'https://github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)/pull/(?P<number>\d+)'
    r'(?:[/?#].*)?\Z'
)


def parse_pr(text: str) -> tuple[str, str, int]:
    """Read `owner/repo#123` or a pull request URL into its parts."""
    match = _REF.match(text) or _URL.match(text)
    if match is None:
        raise ValueError(f'{text!r} is not owner/repo#number or a pull request URL')
    return match['owner'], match['repo'], int(match['number'])


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='review-route',
        description=(
            'Suggest who to ask to review a pull request: whoever covers its area '
            'and has room. Every line of output says why.'
        ),
    )
    parser.add_argument('pr', metavar='PR', help='owner/repo#number, or the pull request URL')
    return parser


def _github() -> GitHub:
    """The GitHub client; the tests replace this."""
    return GhCli()


def run(argv: Sequence[str] | None = None, github: GitHub | None = None) -> int:
    """Route one pull request, returning the exit status."""
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        owner, repo, number = parse_pr(args.pr)
    except ValueError as e:
        parser.error(str(e))
    if owner.lower() != ORG:
        print(f'{owner}/{repo}#{number} is not routed: only {ORG} repositories are.')
        return 1
    # GitHub doesn't care about the case of a repository's name, but the table does.
    owner, repo = ORG, repo.lower()
    gh = github or _github()

    def load(login: str) -> int:
        return gh.open_requests(login, ORG)

    try:
        if repo in REVIEWERS:
            pr = gh.pull_request(owner, repo, number)
        else:
            # `route` refuses these on the repository alone, so there's no
            # need to read the pull request first.
            pr = PullRequest(owner=owner, repo=repo, number=number, author='')
        decision = route(pr, load)
    except GitHubError as e:
        print(f'review-route: {e}', file=sys.stderr)
        return 1
    for line in decision.lines:
        print(line)
    if decision.refused:
        return 1
    # Always end on this line, so a script can read the answer from it.
    print(f'Suggested reviewer: {decision.reviewer or "none"}')
    return 0


def main() -> None:
    """Entry point for the `review-route` console script."""
    sys.exit(run())
