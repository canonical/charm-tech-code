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


"""Everything that talks to GitHub, through the author's own `gh` login.

There is no token here and none in the routing table: `gh` uses whatever
login the person running the command has, which is also who the review
request comes from. Only REST endpoints are used. In particular the request
goes through `POST .../requested_reviewers` rather than `gh pr edit`, which
fails on repositories affected by the Projects (classic) deprecation.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from typing import Any, Protocol

from ._models import ChangedFile, PullRequest, is_bot

# GitHub's largest page size. Pages are walked by number rather than with
# `--paginate`, which needs `--slurp` (a recent `gh`) to give one JSON value.
PER_PAGE = 100


class GitHubError(RuntimeError):
    """A `gh` call failed; the message says which and why."""


class GitHub(Protocol):
    """What routing needs from GitHub. The tests replace it."""

    def pull_request(self, owner: str, repo: str, number: int) -> PullRequest:
        """Read the pull request."""
        ...

    def open_requests(self, login: str, owner: str, repos: Sequence[str]) -> int:
        """Count open pull requests in `owner`'s `repos` where `login` is personally requested."""
        ...

    def request_review(self, owner: str, repo: str, number: int, login: str) -> None:
        """Request a review from `login`."""
        ...


def _gh(endpoint: str, *options: str) -> Any:
    """Run `gh api <endpoint> <options>` and parse its output as JSON."""
    # `gh` is called by name so that the user's PATH resolves it, and the
    # arguments are built in this module.
    result = subprocess.run(
        ['gh', 'api', endpoint, *options],  # ruff: ignore[start-process-with-partial-path]
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        detail = ' '.join((result.stderr or result.stdout or 'no output').split())[:300]
        raise GitHubError(f'gh api {endpoint} failed: {detail}')
    return json.loads(result.stdout) if result.stdout.strip() else None


def _pages(endpoint: str) -> list[Any]:
    """Every item of a list endpoint, a page at a time."""
    items: list[Any] = []
    page = 1
    while True:
        sep = '&' if '?' in endpoint else '?'
        batch = _gh(f'{endpoint}{sep}per_page={PER_PAGE}&page={page}') or []
        items.extend(batch)
        if len(batch) < PER_PAGE:
            return items
        page += 1


class GhCli:
    """`GitHub`, through the `gh` command line."""

    def pull_request(self, owner: str, repo: str, number: int) -> PullRequest:
        """Read the pull request, its files and its reviews."""
        base = f'repos/{owner}/{repo}/pulls/{number}'
        pr = _gh(base)
        user = pr.get('user') or {}
        author = user.get('login') or 'ghost'
        files = tuple(
            ChangedFile(path=f['filename'], lines=f.get('additions', 0) + f.get('deletions', 0))
            for f in _pages(f'{base}/files')
        )
        reviewed: list[str] = []
        for review in _pages(f'{base}/reviews'):
            login = (review.get('user') or {}).get('login')
            if (
                login
                and login != author
                and review.get('state') != 'PENDING'
                and login not in reviewed
            ):
                reviewed.append(login)
        return PullRequest(
            owner=owner,
            repo=repo,
            number=number,
            author=author,
            draft=bool(pr.get('draft')),
            is_open=pr.get('state') == 'open',
            author_is_bot=is_bot(author, account_type=user.get('type')),
            files=files,
            requested=tuple(u['login'] for u in pr.get('requested_reviewers') or []),
            requested_teams=tuple(t['slug'] for t in pr.get('requested_teams') or []),
            reviewed=tuple(reviewed),
        )

    def open_requests(self, login: str, owner: str, repos: Sequence[str]) -> int:
        """Count with the search API, `user-review-requested:`, which leaves out team requests.

        The search is over the whole organisation and the results are filtered
        to `repos`, rather than naming each repository in the query, so that
        the query stays short however long the list gets.
        """
        wanted = {f'{owner}/{r}'.lower() for r in repos}
        query = f'is:pr is:open user-review-requested:{login} org:{owner}'
        count = 0
        page = 1
        while True:
            data = _gh(
                'search/issues',
                '--method',
                'GET',
                '-f',
                f'q={query}',
                '-f',
                f'per_page={PER_PAGE}',
                '-f',
                f'page={page}',
            )
            items = data.get('items') or []
            for item in items:
                # .../repos/<owner>/<name>
                repo = '/'.join(item.get('repository_url', '').split('/')[-2:]).lower()
                if repo in wanted:
                    count += 1
            if len(items) < PER_PAGE:
                return count
            page += 1

    def request_review(self, owner: str, repo: str, number: int, login: str) -> None:
        """Request the review through REST, not `gh pr edit`."""
        _gh(
            f'repos/{owner}/{repo}/pulls/{number}/requested_reviewers',
            '--method',
            'POST',
            '-f',
            f'reviewers[]={login}',
        )
