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

Everything here takes the pull request and a way to look up a person's load,
and returns a decision with one line of reasoning per step, so the same code
routes a live pull request and replays a historical one. The console script is
what reads GitHub and makes the request.
"""

from __future__ import annotations

import collections
import dataclasses
import enum
from collections.abc import Callable, Sequence

from ._config import LEAST_LOADED, Config, Rule
from ._models import ChangedFile, PullRequest


class Outcome(enum.Enum):
    """What should happen once the decision is made."""

    REQUEST = 'request'
    """Request a review from `Decision.reviewer`."""
    DRAFT = 'draft'
    """A reviewer was chosen, but the pull request is a draft."""
    ALREADY_REQUESTED = 'already-requested'
    """Someone is already requested, and `add` wasn't given."""
    BOT = 'bot'
    """A bot opened it; those have their own handling."""
    REFUSED = 'refused'
    """The repository isn't routed, or the pull request is closed."""
    NOBODY = 'nobody'
    """Every candidate was the author, already requested or already reviewed."""


@dataclasses.dataclass(frozen=True)
class Area:
    """The rule that most of a pull request's changed lines fall under."""

    rule: Rule
    lines: int
    total: int
    files: tuple[ChangedFile, ...]


@dataclasses.dataclass(frozen=True)
class Decision:
    """The choice, and the reasons for it, one line each."""

    outcome: Outcome
    lines: tuple[str, ...]
    reviewer: str | None = None
    area: Area | None = None
    rule: Rule | None = None
    """The rule the reviewer came from (after any fall-through)."""
    loads: dict[str, int] = dataclasses.field(default_factory=dict)
    over_threshold: tuple[str, ...] = ()
    """Candidates passed over because they had more than the threshold open."""
    all_over: bool = False
    """Everyone in the final rule was over the threshold, so the least loaded was taken."""


def rule_for_file(config: Config, repo: str, path: str, *, after: int = 0) -> Rule:
    """The first rule for `repo` numbered above `after` whose paths match `path`.

    With no match, the repository's default rule.
    """
    for rule in config.rules_for(repo):
        if rule.number > after and rule.matches(path):
            return rule
    return config.default_rule(repo)


def choose_area(
    config: Config, repo: str, files: Sequence[ChangedFile], *, after: int = 0
) -> Area:
    """The rule with the most changed lines, ties going to the earlier rule.

    `after` skips the rules up to and including that number, which is how a
    `then = "repo"` rule hands its files on.
    """
    by_rule: dict[int, list[ChangedFile]] = collections.defaultdict(list)
    rules: dict[int, Rule] = {}
    for f in files:
        rule = rule_for_file(config, repo, f.path, after=after)
        rules[rule.number] = rule
        by_rule[rule.number].append(f)
    total = sum(f.lines for f in files)
    if not by_rule:
        return Area(rule=config.default_rule(repo), lines=0, total=0, files=())
    number = min(by_rule, key=lambda n: (-sum(f.lines for f in by_rule[n]), n))
    chosen = by_rule[number]
    return Area(
        rule=rules[number], lines=sum(f.lines for f in chosen), total=total, files=tuple(chosen)
    )


def _names(names: Sequence[str]) -> str:
    if len(names) == 1:
        return names[0]
    return ', '.join(names[:-1]) + ' and ' + names[-1]


def _has(names: Sequence[str]) -> str:
    return 'has' if len(names) == 1 else 'have'


def route(
    pr: PullRequest,
    config: Config,
    load: Callable[[str], int],
    *,
    add: bool = False,
) -> Decision:
    """Decide who to ask to review `pr`.

    `load(login)` is the number of open pull requests where `login` is
    personally requested, across the repositories in the routing table. It is
    called at most once per person.
    """
    if pr.repo in config.excluded:
        return Decision(Outcome.REFUSED, (f'{pr.ref} is not routed: {config.excluded[pr.repo]}',))
    if pr.repo not in config.repos:
        return Decision(
            Outcome.REFUSED,
            (f'{pr.ref} is not routed: {pr.repo} is not in the routing table.',),
        )
    if not pr.is_open:
        return Decision(Outcome.REFUSED, (f'{pr.ref} is closed, so nobody is requested.',))
    if pr.author_is_bot:
        return Decision(
            Outcome.BOT,
            (f'{pr.author} is a bot, so nobody is requested: bot PRs have their own handling.',),
        )
    lines: list[str] = []
    if pr.requested:
        if not add:
            return Decision(
                Outcome.ALREADY_REQUESTED,
                (
                    f'Already requested: {_names(pr.requested)}, so nobody is added '
                    '(use --add to add another reviewer).',
                ),
            )
        lines.append(
            f'Already requested: {_names(pr.requested)}; adding another because of --add.'
        )

    area = choose_area(config, pr.repo, pr.files)
    lines.append(f'Area: {area.rule.label(pr.repo)} ({area.lines} of {area.total} changed lines)')

    skip: dict[str, str] = {}
    for login in pr.reviewed:
        skip[login] = 'has already reviewed'
    for login in pr.requested:
        skip[login] = 'is already requested'
    skip[pr.author] = 'is the author'

    loads: dict[str, int] = {}

    def load_of(login: str) -> int:
        if login not in loads:
            loads[login] = load(login)
        return loads[login]

    rule = area.rule
    over_threshold: list[str] = []
    while True:
        skipped = [r for r in rule.reviewers if r in skip]
        if skipped:
            lines.append('Not asking ' + '; '.join(f'{r}, who {skip[r]}' for r in skipped) + '.')
        candidates = [r for r in rule.reviewers if r not in skip]
        next_rule = (
            choose_area(config, pr.repo, area.files, after=rule.number).rule if rule.then else None
        )
        if not candidates:
            if next_rule is not None:
                lines.append(
                    f'Nobody else in that rule, so on to the {next_rule.label(pr.repo)} rule.'
                )
                rule = next_rule
                continue
            lines.append('Nobody else in that rule to ask, so pick a reviewer by hand.')
            return Decision(Outcome.NOBODY, tuple(lines), area=area, rule=rule, loads=loads)
        lines.append('Candidates: ' + ', '.join(f'{c} ({load_of(c)} open)' for c in candidates))
        all_over = False
        if rule.pick == LEAST_LOADED:
            # Ties go to the earlier name in the rule.
            choice = min(candidates, key=lambda c: (load_of(c), candidates.index(c)))
            if len(candidates) == 1:
                lines.append(f'{choice} is the only candidate, so: {choice}')
            else:
                lines.append(
                    f'{choice} has the fewest open requests ({load_of(choice)}), so: {choice}'
                )
        else:
            under = [c for c in candidates if load_of(c) <= config.threshold]
            if under:
                choice = under[0]
                passed = candidates[: candidates.index(choice)]
                over_threshold.extend(passed)
                if passed:
                    lines.append(
                        f'{_names(passed)} {_has(passed)} more than {config.threshold} open '
                        f'requests, so: {choice}'
                    )
                else:
                    lines.append(
                        f'{choice} has no more than {config.threshold} open requests, so: {choice}'
                    )
            elif next_rule is not None:
                over_threshold.extend(candidates)
                lines.append(
                    f'{_names(candidates)} {_has(candidates)} more than {config.threshold} open '
                    f'requests, so on to the {next_rule.label(pr.repo)} rule.'
                )
                rule = next_rule
                continue
            else:
                over_threshold.extend(candidates)
                all_over = True
                choice = min(candidates, key=lambda c: (load_of(c), candidates.index(c)))
                who = 'Everyone' if len(candidates) > 1 else candidates[0]
                lines.append(
                    f'{who} has more than {config.threshold} open requests, '
                    f'so the least loaded: {choice}'
                )
        break

    outcome = Outcome.REQUEST
    if pr.draft:
        outcome = Outcome.DRAFT
        lines.append(
            f'{pr.ref} is a draft, so nothing is requested; mark it ready and run this again '
            f'to request {choice}.'
        )
    return Decision(
        outcome,
        tuple(lines),
        reviewer=choice,
        area=area,
        rule=rule,
        loads=loads,
        over_threshold=tuple(over_threshold),
        all_over=all_over,
    )
