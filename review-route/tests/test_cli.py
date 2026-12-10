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
`GhCli`.
"""

from __future__ import annotations

import json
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
        self.load_queries: list[tuple[str, str, tuple[str, ...]]] = []

    def pull_request(self, owner: str, repo: str, number: int) -> PullRequest:
        assert self.pull is not None, 'the pull request should not have been read'
        return self.pull

    def open_requests(self, login: str, owner: str, repos: Sequence[str]) -> int:
        self.load_queries.append((login, owner, tuple(repos)))
        return self.loads.get(login, 0)


def operator_pr(**kwargs: object) -> PullRequest:
    defaults: dict[str, object] = dict(
        owner='canonical',
        repo='operator',
        number=3007,
        author='tonyandrewmeyer',
        files=(ChangedFile('ops/model.py'), ChangedFile('docs/x.md')),
    )
    defaults.update(kwargs)
    return PullRequest(**defaults)  # type: ignore[arg-type]


LOADS = {'james-garner-canonical': 9, 'tromai': 3}


def test_suggests_a_reviewer(capsys: pytest.CaptureFixture[str]):
    gh = FakeGitHub(operator_pr(), LOADS)
    assert _cli.run(['canonical/operator#3007'], gh) == 0
    assert capsys.readouterr().out.splitlines() == [
        'Area: operator',
        'Candidates: james-garner-canonical (9 open), tromai (3 open)',
        'james-garner-canonical has more than 8 open requests, so: tromai',
        'Suggested reviewer: tromai',
    ]


def test_load_is_counted_in_the_routed_repos():
    gh = FakeGitHub(operator_pr(), LOADS)
    _cli.run(['canonical/operator#3007'], gh)
    _, owner, repos = gh.load_queries[0]
    assert owner == 'canonical'
    assert 'charmlibs' not in repos
    assert 'operator' in repos


@pytest.mark.parametrize(
    'url',
    [
        'https://github.com/canonical/operator/pull/3007',
        'https://github.com/canonical/operator/pull/3007/files',
        'https://github.com/canonical/operator/pull/3007/commits',
        'https://github.com/canonical/operator/pull/3007#issuecomment-1',
    ],
)
def test_accepts_a_url(url: str):
    gh = FakeGitHub(operator_pr(), LOADS)
    assert _cli.run([url], gh) == 0


def test_existing_request_gets_no_suggestion():
    gh = FakeGitHub(operator_pr(requested=('benhoyt',)), LOADS)
    assert _cli.run(['canonical/operator#3007'], gh) == 0


def test_bot_pr_gets_no_suggestion(capsys: pytest.CaptureFixture[str]):
    gh = FakeGitHub(operator_pr(author='dependabot[bot]', author_is_bot=True), LOADS)
    assert _cli.run(['canonical/operator#3007'], gh) == 0
    assert gh.load_queries == []
    assert 'is a bot' in capsys.readouterr().out


def test_charmlibs_is_refused_without_reading_it(capsys: pytest.CaptureFixture[str]):
    gh = FakeGitHub(None)
    assert _cli.run(['canonical/charmlibs#100'], gh) == 1
    assert capsys.readouterr().out == (
        'canonical/charmlibs#100 is not routed: charmlibs has its own CODEOWNERS routing.\n'
    )


def test_bad_pr_argument_is_a_usage_error():
    with pytest.raises(SystemExit) as excinfo:
        _cli.run(['operator 3007'], FakeGitHub())
    assert excinfo.value.code == 2


def test_github_failure_is_reported(capsys: pytest.CaptureFixture[str]):
    class Failing(FakeGitHub):
        def pull_request(self, owner: str, repo: str, number: int) -> PullRequest:
            raise GitHubError('gh api repos/x failed: HTTP 404')

    assert _cli.run(['canonical/operator#3007'], Failing()) == 1
    assert 'HTTP 404' in capsys.readouterr().err


# --- GhCli, with `subprocess.run` replaced


def _completed(stdout: str, returncode: int = 0, stderr: str = '') -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


def test_open_requests_counts_only_the_given_repos():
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
    assert p.files == (ChangedFile('ops/a.py'),)
    assert p.reviewed == ('tromai',)
    assert p.requested == ('benhoyt',)
    assert p.is_open
    assert not p.author_is_bot


def test_gh_failure_becomes_github_error():
    with (
        mock.patch.object(
            subprocess, 'run', return_value=_completed('', 1, 'gh: Not Found (HTTP 404)')
        ),
        pytest.raises(GitHubError, match='HTTP 404'),
    ):
        _github.GhCli().pull_request('canonical', 'operator', 1)


def test_pull_request_leaves_out_bot_review_requests():
    pull = {
        'user': {'login': 'tonyandrewmeyer', 'type': 'User'},
        'state': 'open',
        'requested_reviewers': [{'login': 'Copilot', 'type': 'Bot'}],
    }

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        endpoint = args[2]
        if '/files' in endpoint or '/reviews' in endpoint:
            return _completed('[]')
        return _completed(json.dumps(pull))

    with mock.patch.object(subprocess, 'run', side_effect=fake_run):
        p = _github.GhCli().pull_request('canonical', 'operator', 1)
    assert p.requested == ()


def test_open_requests_reads_every_page():
    item = {'repository_url': 'https://api.github.com/repos/canonical/operator'}
    pages = {'1': [item] * _github.PER_PAGE, '2': [item] * 3}

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        page = next(a for a in args if a.startswith('page=')).removeprefix('page=')
        return _completed(json.dumps({'items': pages[page]}))

    with mock.patch.object(subprocess, 'run', side_effect=fake_run) as run:
        count = _github.GhCli().open_requests('tromai', 'canonical', ['operator'])
    assert count == _github.PER_PAGE + 3
    assert run.call_count == 2


def test_pull_request_reads_every_page_of_files():
    pull = {'user': {'login': 'tonyandrewmeyer', 'type': 'User'}, 'state': 'closed'}
    pages = {
        '1': [{'filename': f'ops/{i}.py'} for i in range(_github.PER_PAGE)],
        '2': [{'filename': 'ops/last.py'}],
    }

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        endpoint = args[2]
        if '/files' in endpoint:
            return _completed(json.dumps(pages[endpoint.rsplit('page=', 1)[1]]))
        if '/reviews' in endpoint:
            return _completed('[]')
        return _completed(json.dumps(pull))

    with mock.patch.object(subprocess, 'run', side_effect=fake_run):
        p = _github.GhCli().pull_request('canonical', 'operator', 1)
    assert len(p.files) == _github.PER_PAGE + 1
    assert p.files[-1].path == 'ops/last.py'
    assert not p.is_open


def test_repository_name_case_is_ignored():
    gh = FakeGitHub(operator_pr(), LOADS)
    with mock.patch.object(gh, 'pull_request', wraps=gh.pull_request) as read:
        assert _cli.run(['Canonical/Operator#3007'], gh) == 0
    read.assert_called_once_with('canonical', 'operator', 3007)


def test_other_owners_are_refused_without_reading_them(capsys: pytest.CaptureFixture[str]):
    gh = FakeGitHub(None)
    assert _cli.run(['tonyandrewmeyer/operator#5'], gh) == 1
    assert capsys.readouterr().out == (
        'tonyandrewmeyer/operator#5 is not routed: only canonical repositories are.\n'
    )
