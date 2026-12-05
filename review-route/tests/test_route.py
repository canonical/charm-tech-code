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

`route` is pure: the load lookup is a dict here, and the routing table is the
one the package ships unless a test needs its own.
"""

from __future__ import annotations

from collections.abc import Mapping
from importlib.resources import files

import pytest

from charm_tech_code.review_route._config import Config, load_config, parse_config
from charm_tech_code.review_route._models import ChangedFile, PullRequest, is_bot
from charm_tech_code.review_route._route import Outcome, choose_area, route

CONFIG = load_config()

JAMES = 'james-garner-canonical'
NHAN = 'tromai'
DAVID = 'dwilding'
BEN = 'benhoyt'
TONY = 'tonyandrewmeyer'
HARRY = 'hpidcock'
MATT = 'MattPatchava'


def pr(repo: str = 'operator', *files: tuple[str, int], **kwargs: object) -> PullRequest:
    defaults: dict[str, object] = {'author': TONY, 'number': 3007, 'owner': 'canonical'}
    defaults.update(kwargs)
    return PullRequest(
        repo=repo,
        files=tuple(ChangedFile(path, lines) for path, lines in files),
        **defaults,  # type: ignore[arg-type]
    )


class Loads:
    """A load lookup that records who was looked up."""

    def __init__(self, loads: Mapping[str, int]):
        self.loads = dict(loads)
        self.asked: list[str] = []

    def __call__(self, login: str) -> int:
        self.asked.append(login)
        return self.loads.get(login, 0)


def decide(p: PullRequest, loads: Mapping[str, int], config: Config = CONFIG, **kwargs: bool):
    return route(p, config, Loads(loads), **kwargs)


# --- Area


def test_area_is_the_rule_with_most_changed_lines():
    area = choose_area(
        CONFIG, 'operator', [ChangedFile('ops/model.py', 412), ChangedFile('docs/a.md', 19)]
    )
    assert area.rule.number == 2
    assert (area.lines, area.total) == (412, 431)


def test_mostly_docs_goes_to_the_docs_rule():
    area = choose_area(
        CONFIG, 'operator', [ChangedFile('ops/model.py', 3), ChangedFile('docs/a.md', 40)]
    )
    assert area.rule.number == 1
    assert area.files == (ChangedFile('docs/a.md', 40),)


def test_area_tie_goes_to_the_earlier_rule():
    area = choose_area(
        CONFIG, 'operator', [ChangedFile('ops/a.py', 5), ChangedFile('README.md', 5)]
    )
    assert area.rule.number == 1


@pytest.mark.parametrize('path', ['AGENTS.md', 'CLAUDE.md', 'CHANGES.md', 'docs/conf.py'])
def test_agent_files_changelogs_and_docs_config_count_as_docs(path: str):
    assert choose_area(CONFIG, 'jubilant', [ChangedFile(path, 1)]).rule.number == 1


def test_no_files_goes_to_the_repo_rule():
    area = choose_area(CONFIG, 'pebble', [])
    assert area.rule.number == 3
    assert area.total == 0


def test_unmatched_file_falls_back_to_the_repo_default_rule():
    config = parse_config(
        """
threshold = 8
repos = ["operator"]
[[rule]]
repo = "operator"
paths = ["ops/**"]
reviewers = ["a"]
[[rule]]
repo = "operator"
paths = ["test/**"]
reviewers = ["b"]
"""
    )
    assert choose_area(config, 'operator', [ChangedFile('tox.ini', 3)]).rule.number == 1


def test_area_line_says_how_many_lines():
    d = decide(pr('operator', ('ops/model.py', 412), ('docs/a.md', 19)), {JAMES: 9, NHAN: 3})
    assert d.lines[0] == 'Area: operator (412 of 431 changed lines)'


# --- Threshold and least-loaded


def test_first_candidate_under_threshold():
    d = decide(pr('operator', ('ops/model.py', 10)), {JAMES: 8, NHAN: 0})
    assert d.outcome is Outcome.REQUEST
    assert d.reviewer == JAMES
    assert d.over_threshold == ()
    assert f'{JAMES} has no more than 8 open requests, so: {JAMES}' in d.lines


def test_first_candidate_over_threshold_passes_to_the_next():
    d = decide(pr('operator', ('ops/model.py', 412)), {JAMES: 9, NHAN: 3})
    assert d.reviewer == NHAN
    assert d.over_threshold == (JAMES,)
    assert d.lines[1:] == (
        f'Candidates: {JAMES} (9 open), {NHAN} (3 open)',
        f'{JAMES} has more than 8 open requests, so: {NHAN}',
    )


def test_everyone_over_threshold_takes_the_least_loaded():
    d = decide(pr('pebble', ('internals/x.go', 10)), {HARRY: 12, MATT: 10})
    assert d.reviewer == MATT
    assert d.all_over
    assert d.lines[-1] == f'Everyone has more than 8 open requests, so the least loaded: {MATT}'


def test_least_loaded_tie_goes_to_the_earlier_name():
    d = decide(pr('pebble', ('x.go', 1)), {HARRY: 10, MATT: 10})
    assert d.reviewer == HARRY


def test_least_loaded_rule_ignores_the_threshold():
    loads = {JAMES: 2, NHAN: 1, BEN: 0, DAVID: 4}
    d = decide(pr('hyrum', ('src/hyrum/x.py', 30)), loads)
    assert d.reviewer == BEN
    assert d.over_threshold == ()
    assert not d.all_over
    assert d.lines[-1] == f'{BEN} has the fewest open requests (0), so: {BEN}'


def test_least_loaded_rule_drops_the_author():
    d = decide(
        pr('charmlint', ('x.py', 1), author=BEN), {JAMES: 2, NHAN: 1, BEN: 0, DAVID: 4, TONY: 3}
    )
    assert d.reviewer == NHAN
    assert f'Not asking {BEN}, who is the author.' in d.lines


def test_api_demo_server_is_with_the_tooling_repos():
    d = decide(
        pr('api_demo_server', ('app.py', 1), author=MATT),
        {JAMES: 3, NHAN: 3, BEN: 3, DAVID: 3, TONY: 1},
    )
    assert d.rule is CONFIG.rules[-1]
    assert d.reviewer == TONY


def test_threshold_is_inclusive():
    text = files('charm_tech_code.review_route').joinpath('routing.toml').read_text()
    config = parse_config(text.replace('threshold = 8', 'threshold = 5'))
    d = route(pr('operator', ('ops/x.py', 1)), config, Loads({JAMES: 5}))
    assert d.reviewer == JAMES


def test_each_load_is_looked_up_once():
    loads = Loads({DAVID: 20, JAMES: 1})
    route(pr('charm-tech-code', ('README.md', 5)), CONFIG, loads)
    assert sorted(loads.asked) == sorted(set(loads.asked))


# --- Docs first, then the repo's rule


def test_docs_go_to_david_when_he_has_room():
    d = decide(pr('operator', ('docs/howto/x.md', 50)), {DAVID: 8, JAMES: 0})
    assert d.reviewer == DAVID
    assert d.rule is CONFIG.rules[0]


def test_docs_fall_through_to_the_repo_rule_when_david_is_over():
    d = decide(pr('operator', ('docs/howto/x.md', 50)), {DAVID: 9, JAMES: 20, NHAN: 4})
    assert d.reviewer == NHAN
    assert d.rule is CONFIG.rules[1]
    assert d.over_threshold == (DAVID, JAMES)
    assert f'{DAVID} has more than 8 open requests, so on to the operator rule.' in d.lines


def test_docs_fall_through_uses_the_repo_rules_pick():
    loads = {DAVID: 30, JAMES: 4, NHAN: 2, BEN: 7, TONY: 0}
    d = decide(pr('hyrum', ('README.md', 50), author=TONY), loads)
    # The tooling rule takes the least loaded; David is in it too, but has the most.
    assert d.reviewer == NHAN
    assert d.rule is CONFIG.rules[-1]


def test_docs_by_david_go_straight_to_the_repo_rule():
    d = decide(pr('jubilant', ('docs/index.md', 10), author=DAVID), {NHAN: 1})
    assert d.reviewer == NHAN
    assert f'Not asking {DAVID}, who is the author.' in d.lines
    assert 'Nobody else in that rule, so on to the jubilant rule.' in d.lines


def test_little_docs_in_a_code_pr_goes_by_the_code():
    d = decide(pr('operator', ('ops/model.py', 200), ('README.md', 1)), {DAVID: 0, JAMES: 0})
    assert d.reviewer == JAMES


# --- Who isn't a candidate


def test_already_reviewed_is_not_asked_again():
    d = decide(pr('operator', ('ops/x.py', 1), reviewed=(JAMES,)), {JAMES: 0, NHAN: 0})
    assert d.reviewer == NHAN
    assert f'Not asking {JAMES}, who has already reviewed.' in d.lines


def test_existing_request_adds_nobody():
    d = decide(pr('operator', ('ops/x.py', 1), requested=(BEN,)), {})
    assert d.outcome is Outcome.ALREADY_REQUESTED
    assert d.reviewer is None
    assert d.lines == (
        f'Already requested: {BEN}, so nobody is added (use --add to add another reviewer).',
    )


def test_existing_request_with_add_adds_someone_else():
    d = decide(pr('operator', ('ops/x.py', 1), requested=(JAMES,)), {NHAN: 0}, add=True)
    assert d.outcome is Outcome.REQUEST
    assert d.reviewer == NHAN
    assert f'Not asking {JAMES}, who is already requested.' in d.lines


def test_team_request_does_not_block_a_person():
    d = decide(pr('operator', ('ops/x.py', 1), requested_teams=('charm-tech',)), {})
    assert d.outcome is Outcome.REQUEST


def test_nobody_left():
    d = decide(pr('charm-tech', ('x.py', 1), author=BEN), {})
    assert d.outcome is Outcome.NOBODY
    assert d.reviewer is None
    assert d.lines[-1] == 'Nobody else in that rule to ask, so pick a reviewer by hand.'


# --- Refusals, drafts and bots


def test_charmlibs_is_refused_with_the_configured_reason():
    loads = Loads({})
    d = route(pr('charmlibs', ('x.py', 1)), CONFIG, loads)
    assert d.outcome is Outcome.REFUSED
    assert d.lines == (
        'canonical/charmlibs#3007 is not routed: charmlibs has its own CODEOWNERS routing.',
    )
    assert loads.asked == []


def test_unknown_repo_is_refused():
    d = decide(pr('juju', ('x.go', 1)), {})
    assert d.outcome is Outcome.REFUSED
    assert 'juju is not in the routing table' in d.lines[0]


def test_closed_pr_is_refused():
    d = decide(pr('operator', ('ops/x.py', 1), is_open=False), {})
    assert d.outcome is Outcome.REFUSED


def test_draft_gets_the_choice_but_no_request():
    d = decide(pr('operator', ('ops/x.py', 1), draft=True), {JAMES: 9, NHAN: 1})
    assert d.outcome is Outcome.DRAFT
    assert d.reviewer == NHAN
    assert d.lines[-1] == (
        'canonical/operator#3007 is a draft, so nothing is requested; '
        f'mark it ready and run this again to request {NHAN}.'
    )


def test_bot_author_is_skipped():
    loads = Loads({})
    d = route(
        pr('operator', ('uv.lock', 100), author='dependabot[bot]', author_is_bot=True),
        CONFIG,
        loads,
    )
    assert d.outcome is Outcome.BOT
    assert d.reviewer is None
    assert 'bot PRs have their own handling' in d.lines[0]
    assert loads.asked == []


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
