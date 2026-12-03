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


"""The console script: a pull request in, a reviewer requested, every step explained.

This is the package's only I/O: it reads the pull request and everyone's load
through `gh`, hands them to `route`, prints its reasons, and makes the request.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys
from collections.abc import Sequence

from ._config import ConfigError, load_config
from ._constants import ORG
from ._github import GhCli, GitHub, GitHubError
from ._models import PullRequest
from ._route import Outcome, route

_REF = re.compile(r'(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)#(?P<number>\d+)\Z')
_URL = re.compile(
    r'https://github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)/pull/(?P<number>\d+)/?\Z'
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
            'Request a review of a pull request from whoever the routing table '
            'says covers its area and has room. Every line of output says why.'
        ),
    )
    parser.add_argument('pr', metavar='PR', help='owner/repo#number, or the pull request URL')
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='print the choice and its reasons, and request nobody',
    )
    parser.add_argument(
        '--add',
        action='store_true',
        help='request a reviewer even if someone is already requested',
    )
    parser.add_argument(
        '--config',
        type=pathlib.Path,
        metavar='PATH',
        help='a routing table to use instead of the one in the package, to try out a change',
    )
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
    try:
        config = load_config(args.config)
    except (ConfigError, OSError) as e:
        print(f'review-route: the routing table: {e}', file=sys.stderr)
        return 1
    gh = github or _github()

    def load(login: str) -> int:
        return gh.open_requests(login, ORG, config.repos)

    try:
        if repo in config.excluded or repo not in config.repos:
            # `route` refuses these on the repository alone, so there's no
            # need to read the pull request first.
            pr = PullRequest(owner=owner, repo=repo, number=number, author='')
        else:
            pr = gh.pull_request(owner, repo, number)
        decision = route(pr, config, load, add=args.add)
        for line in decision.lines:
            print(line)
        if decision.outcome is Outcome.REFUSED:
            return 1
        if decision.outcome is not Outcome.REQUEST or decision.reviewer is None:
            return 0
        if args.dry_run:
            print(f'Dry run, so no review was requested from {decision.reviewer}.')
            return 0
        gh.request_review(owner, repo, number, decision.reviewer)
    except GitHubError as e:
        print(f'review-route: {e}', file=sys.stderr)
        return 1
    print(f'Requested review from {decision.reviewer}.')
    return 0


def main() -> None:
    """Entry point for the `review-route` console script."""
    sys.exit(run())
