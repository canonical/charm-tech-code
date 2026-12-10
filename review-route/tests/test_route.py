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


"""Unit tests for choosing the reviewer.

`route` is pure: the load lookup is a dict here, and the table is the one the
package ships.
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from charm_tech_code.review_route._models import ChangedFile, PullRequest, is_bot
from charm_tech_code.review_route._route import Decision, route
from charm_tech_code.review_route._table import is_docs

JAMES = 'james-garner-canonical'
NHAN = 'tromai'
DAVID = 'dwilding'
BEN = 'benhoyt'
TONY = 'tonyandrewmeyer'


def pr(repo: str = 'operator', *paths: str, **kwargs: object) -> PullRequest:
    defaults: dict[str, object] = {'author': TONY, 'number': 3007, 'owner': 'canonical'}
    defaults.update(kwargs)
    files = tuple(ChangedFile(p) for p in (paths or ('ops/model.py',)))
    return PullRequest(repo=repo, files=files, **defaults)  # type: ignore[arg-type]


class Loads:
    """A load lookup that records who was looked up."""

    def __init__(self, loads: Mapping[str, int]):
        self.loads = dict(loads)
        self.asked: list[str] = []

    def __call__(self, login: str) -> int:
        self.asked.append(login)
        return self.loads.get(login, 0)


def decide(p: PullRequest, loads: Mapping[str, int] | None = None) -> Decision:
    return route(p, Loads(loads or {}))


# --- Code


def test_first_reviewer_under_the_threshold():
    d = decide(pr(), {JAMES: 8, NHAN: 0})
    assert d.reviewer == JAMES
    assert d.lines[-1] == f'{JAMES} has no more than 8 open requests, so: {JAMES}'


def test_reviewer_over_the_threshold_is_passed_over():
    d = decide(pr(), {JAMES: 9, NHAN: 3})
    assert d.reviewer == NHAN
    assert d.lines == (
        'Area: operator',
        f'Candidates: {JAMES} (9 open), {NHAN} (3 open)',
        f'{JAMES} has more than 8 open requests, so: {NHAN}',
    )


def test_everyone_over_the_threshold_takes_the_least_loaded():
    assert decide(pr(), {JAMES: 12, NHAN: 10}).reviewer == NHAN


def test_tooling_takes_the_least_loaded_whatever_the_threshold():
    loads = {JAMES: 1, NHAN: 0, BEN: 0, DAVID: 0}
    assert decide(pr('hyrum', author=NHAN), loads).reviewer == BEN


def test_each_load_is_looked_up_once():
    loads = Loads({JAMES: 9})
    route(pr(), loads)
    assert sorted(loads.asked) == [JAMES, NHAN]


# --- Docs


@pytest.mark.parametrize(
    'path', ['docs/howto/x.md', 'docs/conf.py', 'AGENTS.md', 'ops/CHANGES.md']
)
def test_is_docs(path: str):
    assert is_docs(path)


def test_docs_go_to_david_when_he_has_room():
    d = decide(pr('operator', 'docs/a.md', 'README.md'), {DAVID: 8})
    assert d.reviewer == DAVID


def test_docs_go_to_the_repo_reviewers_when_david_is_over():
    d = decide(pr('operator', 'docs/a.md'), {DAVID: 9})
    assert d.reviewer == JAMES
    assert 'on to the operator reviewers' in d.lines[1]


def test_docs_by_david_go_to_the_repo_reviewers():
    assert decide(pr('jubilant', 'docs/a.md', author=DAVID)).reviewer == NHAN


def test_a_code_pr_with_some_docs_goes_by_the_code():
    assert decide(pr('operator', 'ops/model.py', 'README.md')).reviewer == JAMES


# --- Who isn't asked


def test_author_and_earlier_reviewers_are_not_asked():
    d = decide(pr(author=JAMES, reviewed=(NHAN,)))
    assert d.reviewer is None
    assert d.lines[-2:] == (
        f'Not asking {JAMES}, who is the author; {NHAN}, who has already reviewed.',
        'Nobody left to ask, so pick a reviewer by hand.',
    )


def test_existing_request_adds_nobody():
    loads = Loads({})
    d = route(pr(requested=(BEN,)), loads)
    assert d.reviewer is None
    assert not d.refused
    assert loads.asked == []


def test_bot_author_is_skipped():
    d = decide(pr(author='dependabot[bot]', author_is_bot=True))
    assert (d.reviewer, d.refused) == (None, False)


@pytest.mark.parametrize(
    ('p', 'reason'),
    [
        (pr('charmlibs'), 'charmlibs has its own CODEOWNERS routing.'),
        (pr('juju'), 'juju has no reviewers.'),
        (pr(is_open=False), 'is closed'),
    ],
)
def test_refused(p: PullRequest, reason: str):
    d = decide(p)
    assert (d.reviewer, d.refused) == (None, True)
    assert reason in d.lines[0]


@pytest.mark.parametrize(
    ('login', 'account_type', 'expected'),
    [
        ('dependabot[bot]', None, True),
        ('renovate', None, True),
        ('some-app', 'Bot', True),
        (TONY, 'User', False),
    ],
)
def test_is_bot(login: str, account_type: str | None, expected: bool):
    assert is_bot(login, account_type=account_type) is expected


@pytest.mark.parametrize(
    ('paths', 'area'),
    [
        (('docs/a.md',), 'Area: docs (1 file, all docs)'),
        (('docs/a.md', 'README.md'), 'Area: docs (2 files, all docs)'),
    ],
)
def test_docs_area_counts_the_files(paths: tuple[str, ...], area: str):
    assert decide(pr('operator', *paths)).lines[0] == area


def test_draft_is_flagged_but_still_routed():
    d = decide(pr('operator', is_draft=True))
    assert (
        d.lines[0] == "canonical/operator#3007 is a draft, so request the review once it's ready."
    )
    assert d.reviewer == JAMES
