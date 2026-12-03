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


"""Unit tests for the console script, with GitHub replaced by a fake.

Nothing here runs `gh` or touches the network: `FakeGitHub` stands in for
`GhCli` and records the requests that would have been made.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
from collections.abc import Sequence
from unittest import mock

import pytest

from charm_tech_code.review_route import _cli, _github
from charm_tech_code.review_route._github import GitHubError
from charm_tech_code.review_route._models import ChangedFile, PullRequest


class FakeGitHub:
    def __init__(self, pull: PullRequest | None = None, loads: dict[str, int] | None = None):
        self.pull = pull
        self.loads = loads or {}
        self.requested: list[tuple[str, str, int, str]] = []
        self.load_queries: list[tuple[str, str, tuple[str, ...]]] = []

    def pull_request(self, owner: str, repo: str, number: int) -> PullRequest:
        assert self.pull is not None, 'the pull request should not have been read'
        return self.pull

    def open_requests(self, login: str, owner: str, repos: Sequence[str]) -> int:
        self.load_queries.append((login, owner, tuple(repos)))
        return self.loads.get(login, 0)

    def request_review(self, owner: str, repo: str, number: int, login: str) -> None:
        self.requested.append((owner, repo, number, login))


def operator_pr(**kwargs: object) -> PullRequest:
    defaults: dict[str, object] = dict(
        owner='canonical',
        repo='operator',
        number=3007,
        author='tonyandrewmeyer',
        files=(ChangedFile('ops/model.py', 412), ChangedFile('docs/x.md', 19)),
    )
    defaults.update(kwargs)
    return PullRequest(**defaults)  # type: ignore[arg-type]


LOADS = {'james-garner-canonical': 9, 'tromai': 3}


def test_requests_the_chosen_reviewer(capsys: pytest.CaptureFixture[str]):
    gh = FakeGitHub(operator_pr(), LOADS)
    assert _cli.run(['canonical/operator#3007'], gh) == 0
    assert gh.requested == [('canonical', 'operator', 3007, 'tromai')]
    assert capsys.readouterr().out.splitlines() == [
        'Area: operator (412 of 431 changed lines)',
        'Candidates: james-garner-canonical (9 open), tromai (3 open)',
        'james-garner-canonical has more than 8 open requests, so: tromai',
        'Requested review from tromai.',
    ]


def test_load_is_counted_in_the_configured_repos():
    gh = FakeGitHub(operator_pr(), LOADS)
    _cli.run(['canonical/operator#3007'], gh)
    _, owner, repos = gh.load_queries[0]
    assert owner == 'canonical'
    assert 'charmlibs' not in repos
    assert 'operator' in repos


def test_accepts_a_url():
    gh = FakeGitHub(operator_pr(), LOADS)
    assert _cli.run(['https://github.com/canonical/operator/pull/3007', '--dry-run'], gh) == 0


def test_dry_run_requests_nobody(capsys: pytest.CaptureFixture[str]):
    gh = FakeGitHub(operator_pr(), LOADS)
    assert _cli.run(['--dry-run', 'canonical/operator#3007'], gh) == 0
    assert gh.requested == []
    assert capsys.readouterr().out.splitlines()[-1] == (
        'Dry run, so no review was requested from tromai.'
    )


def test_draft_requests_nobody(capsys: pytest.CaptureFixture[str]):
    gh = FakeGitHub(operator_pr(draft=True), LOADS)
    assert _cli.run(['canonical/operator#3007'], gh) == 0
    assert gh.requested == []
    assert 'is a draft' in capsys.readouterr().out


def test_existing_request_adds_nobody_without_add():
    gh = FakeGitHub(operator_pr(requested=('benhoyt',)), LOADS)
    assert _cli.run(['canonical/operator#3007'], gh) == 0
    assert gh.requested == []


def test_existing_request_with_add():
    gh = FakeGitHub(operator_pr(requested=('benhoyt',)), LOADS)
    assert _cli.run(['--add', 'canonical/operator#3007'], gh) == 0
    assert gh.requested == [('canonical', 'operator', 3007, 'tromai')]


def test_bot_pr_requests_nobody(capsys: pytest.CaptureFixture[str]):
    gh = FakeGitHub(operator_pr(author='dependabot[bot]', author_is_bot=True), LOADS)
    assert _cli.run(['canonical/operator#3007'], gh) == 0
    assert gh.requested == []
    assert gh.load_queries == []
    assert 'is a bot' in capsys.readouterr().out


def test_charmlibs_is_refused_without_reading_it(capsys: pytest.CaptureFixture[str]):
    gh = FakeGitHub(None)
    assert _cli.run(['canonical/charmlibs#100'], gh) == 1
    assert gh.requested == []
    assert capsys.readouterr().out == (
        'canonical/charmlibs#100 is not routed: charmlibs has its own CODEOWNERS routing.\n'
    )


def test_bad_pr_argument_is_a_usage_error():
    with pytest.raises(SystemExit) as excinfo:
        _cli.run(['operator 3007'], FakeGitHub())
    assert excinfo.value.code == 2


def test_alternative_config(tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]):
    path = tmp_path / 'routing.toml'
    path.write_text(
        'threshold = 1\nrepos = ["operator"]\n'
        '[[rule]]\nrepo = "operator"\npaths = ["**"]\nreviewers = ["someone"]\n'
    )
    gh = FakeGitHub(operator_pr(), {})
    assert _cli.run(['--config', str(path), 'canonical/operator#3007'], gh) == 0
    assert gh.requested == [('canonical', 'operator', 3007, 'someone')]


def test_bad_config_is_reported(tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]):
    path = tmp_path / 'routing.toml'
    path.write_text('threshold = "eight"\n')
    assert _cli.run(['--config', str(path), 'canonical/operator#3007'], FakeGitHub()) == 1
    assert 'threshold' in capsys.readouterr().err


def test_github_failure_is_reported(capsys: pytest.CaptureFixture[str]):
    class Failing(FakeGitHub):
        def request_review(self, owner: str, repo: str, number: int, login: str) -> None:
            raise GitHubError('gh api repos/x failed: HTTP 422')

    assert _cli.run(['canonical/operator#3007'], Failing(operator_pr(), LOADS)) == 1
    assert 'HTTP 422' in capsys.readouterr().err


# --- GhCli, with `subprocess.run` replaced


def _completed(stdout: str, returncode: int = 0, stderr: str = '') -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


def test_request_review_uses_the_rest_endpoint():
    with mock.patch.object(subprocess, 'run', return_value=_completed('{}')) as run:
        _github.GhCli().request_review('canonical', 'operator', 3007, 'tromai')
    args = run.call_args.args[0]
    assert args[:3] == ['gh', 'api', 'repos/canonical/operator/pulls/3007/requested_reviewers']
    assert '--method' in args
    assert 'POST' in args
    assert 'reviewers[]=tromai' in args
    assert 'pr' not in args


def test_open_requests_counts_only_configured_repos():
    items = [
        {'repository_url': 'https://api.github.com/repos/canonical/operator'},
        {'repository_url': 'https://api.github.com/repos/canonical/charmlibs'},
        {'repository_url': 'https://api.github.com/repos/canonical/Pebble'},
    ]
    with mock.patch.object(
        subprocess, 'run', return_value=_completed(f'{{"items": {json.dumps(items)}}}')
    ) as run:
        count = _github.GhCli().open_requests('tromai', 'canonical', ['operator', 'pebble'])
    assert count == 2
    query = next(a for a in run.call_args.args[0] if a.startswith('q='))
    assert 'user-review-requested:tromai' in query
    assert 'is:open' in query


def test_pull_request_reads_files_reviews_and_requests():
    pull = {
        'user': {'login': 'tonyandrewmeyer', 'type': 'User'},
        'draft': False,
        'state': 'open',
        'requested_reviewers': [{'login': 'benhoyt'}],
        'requested_teams': [{'slug': 'charm-tech'}],
    }
    files = [{'filename': 'ops/a.py', 'additions': 3, 'deletions': 2}]
    reviews = [
        {'user': {'login': 'tromai'}, 'state': 'COMMENTED'},
        {'user': {'login': 'tromai'}, 'state': 'APPROVED'},
        {'user': {'login': 'tonyandrewmeyer'}, 'state': 'COMMENTED'},
        {'user': {'login': 'dwilding'}, 'state': 'PENDING'},
    ]

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        endpoint = args[2]
        if '/files' in endpoint:
            return _completed(json.dumps(files))
        if '/reviews' in endpoint:
            return _completed(json.dumps(reviews))
        return _completed(json.dumps(pull))

    with mock.patch.object(subprocess, 'run', side_effect=fake_run):
        p = _github.GhCli().pull_request('canonical', 'operator', 1)
    assert p.files == (ChangedFile('ops/a.py', 5),)
    assert p.reviewed == ('tromai',)
    assert p.requested == ('benhoyt',)
    assert p.requested_teams == ('charm-tech',)
    assert p.is_open
    assert not p.author_is_bot


def test_gh_failure_becomes_github_error():
    with (
        mock.patch.object(
            subprocess, 'run', return_value=_completed('', 1, 'gh: Not Found (HTTP 404)')
        ),
        pytest.raises(GitHubError, match='HTTP 404'),
    ):
        _github.GhCli().request_review('canonical', 'operator', 1, 'x')
