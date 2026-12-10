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


"""Choosing the reviewer: pure, with no I/O.

`route` takes the pull request and a way to look up a person's load, and
returns the choice with one line of reasoning per step. The console script is
what reads GitHub and makes the request.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence

from ._models import PullRequest
from ._table import DOCS_REVIEWER, EXCLUDED, LEAST_LOADED, REVIEWERS, THRESHOLD, is_docs


@dataclasses.dataclass(frozen=True)
class Decision:
    """Who to ask, if anyone, and why, one line per step."""

    reviewer: str | None
    lines: tuple[str, ...]
    refused: bool = False
    """The pull request can't be routed at all (an exit status of 1)."""


def _names(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]


def route(pr: PullRequest, load: Callable[[str], int]) -> Decision:
    """Decide who to ask to review `pr`.

    `load(login)` is the number of open pull requests where `login` is
    personally requested, anywhere in the organisation. It is called at most
    once per person.
    """
    if pr.repo in EXCLUDED:
        return Decision(None, (f'{pr.ref} is not routed: {EXCLUDED[pr.repo]}',), refused=True)
    if pr.repo not in REVIEWERS:
        return Decision(
            None, (f'{pr.ref} is not routed: {pr.repo} has no reviewers.',), refused=True
        )
    if not pr.is_open:
        return Decision(None, (f'{pr.ref} is closed, so no suggestion.',), refused=True)
    if pr.author_is_bot:
        return Decision(None, (f'{pr.author} is a bot, so no suggestion.',))
    if pr.requested:
        return Decision(None, (f'Already requested: {_names(pr.requested)}, so no suggestion.',))

    skip = {login: 'has already reviewed' for login in pr.reviewed}
    skip[pr.author] = 'is the author'
    loads: dict[str, int] = {}

    def load_of(login: str) -> int:
        if login not in loads:
            loads[login] = load(login)
        return loads[login]

    lines: list[str] = []
    if pr.is_draft:
        lines.append(f"{pr.ref} is a draft, so request the review once it's ready.")
    if pr.files and all(is_docs(f.path) for f in pr.files):
        count = len(pr.files)
        lines.append(f'Area: docs ({count} file{"" if count == 1 else "s"}, all docs)')
        if DOCS_REVIEWER in skip:
            lines.append(
                f'{DOCS_REVIEWER} {skip[DOCS_REVIEWER]}, so on to the {pr.repo} reviewers.'
            )
        elif load_of(DOCS_REVIEWER) <= THRESHOLD:
            lines.append(
                f'{DOCS_REVIEWER} has {loads[DOCS_REVIEWER]} open requests, so: {DOCS_REVIEWER}'
            )
            return Decision(DOCS_REVIEWER, tuple(lines))
        else:
            lines.append(
                f'{DOCS_REVIEWER} has more than {THRESHOLD} open requests '
                f'({loads[DOCS_REVIEWER]}), so on to the {pr.repo} reviewers.'
            )
    else:
        lines.append(f'Area: {pr.repo}')

    reviewers = REVIEWERS[pr.repo]
    skipped = [r for r in reviewers if r in skip]
    if skipped:
        lines.append('Not asking ' + '; '.join(f'{r}, who {skip[r]}' for r in skipped) + '.')
    candidates = [r for r in reviewers if r not in skip]
    if not candidates:
        lines.append('Nobody left to ask, so pick a reviewer by hand.')
        return Decision(None, tuple(lines))
    lines.append('Candidates: ' + ', '.join(f'{c} ({load_of(c)} open)' for c in candidates))

    # `min` keeps the first of equals, so ties go to the earlier name.
    least = min(candidates, key=load_of)
    if pr.repo in LEAST_LOADED:
        lines.append(f'{least} has the fewest open requests, so: {least}')
        return Decision(least, tuple(lines))
    under = [c for c in candidates if load_of(c) <= THRESHOLD]
    if not under:
        lines.append(
            f'Everyone has more than {THRESHOLD} open requests, so the least loaded: {least}'
        )
        return Decision(least, tuple(lines))
    choice = under[0]
    passed = candidates[: candidates.index(choice)]
    if passed:
        verb = 'has' if len(passed) == 1 else 'have'
        lines.append(f'{_names(passed)} {verb} more than {THRESHOLD} open requests, so: {choice}')
    else:
        lines.append(f'{choice} has no more than {THRESHOLD} open requests, so: {choice}')
    return Decision(choice, tuple(lines))
