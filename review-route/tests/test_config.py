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


"""Unit tests for loading and checking the routing table.

No network and no `gh`: these read TOML text or the packaged file.
"""

from __future__ import annotations

import pathlib

import pytest

from charm_tech_code.review_route._config import (
    LEAST_LOADED,
    ConfigError,
    glob_match,
    load_config,
    parse_config,
)

MINIMAL = """
threshold = 3
repos = ["operator"]
[[rule]]
repo = "operator"
paths = ["**"]
reviewers = ["a"]
"""


def test_packaged_table_loads_as_agreed():
    config = load_config()
    assert config.threshold == 8
    assert 'charmlibs' not in config.repos
    assert config.excluded == {'charmlibs': 'charmlibs has its own CODEOWNERS routing.'}
    assert len(config.repos) == 12
    docs = config.rules[0]
    assert docs.any_repo
    assert docs.paths == ('docs/**', '**/*.md')
    assert docs.reviewers == ('dwilding',)
    assert docs.then == 'repo'
    tooling = config.rules[-1]
    assert tooling.pick == LEAST_LOADED
    assert 'hpidcock' not in tooling.reviewers
    assert 'MattPatchava' not in tooling.reviewers
    assert 'api_demo_server' in tooling.repos


def test_every_configured_repo_has_its_own_rule():
    config = load_config()
    for repo in config.repos:
        assert not config.default_rule(repo).any_repo


def test_load_config_from_path(tmp_path: pathlib.Path):
    path = tmp_path / 'routing.toml'
    path.write_text(MINIMAL)
    config = load_config(path)
    assert config.threshold == 3
    assert config.rules[0].reviewers == ('a',)
    assert config.rules[0].pick == 'first-under-threshold'


@pytest.mark.parametrize(
    ('pattern', 'path', 'expected'),
    [
        ('**/*.md', 'README.md', True),
        ('**/*.md', 'docs/howto/x.md', True),
        ('**/*.md', 'AGENTS.md', True),
        ('**/*.md', 'ops/model.py', False),
        ('docs/**', 'docs/conf.py', True),
        ('docs/**', 'docs/a/b/c.py', True),
        ('docs/**', 'test/docs/x.py', False),
        ('**', 'anything/at/all.go', True),
        ('*.py', 'setup.py', True),
        ('*.py', 'ops/model.py', False),
        ('ops/?.py', 'ops/a.py', True),
        ('ops/?.py', 'ops/ab.py', False),
        ('a.b', 'axb', False),
    ],
)
def test_glob_match(pattern: str, path: str, expected: bool):
    assert glob_match(pattern, path) is expected


@pytest.mark.parametrize(
    ('text', 'message'),
    [
        ('threshold = [', 'not valid TOML'),
        (MINIMAL + 'colour = "blue"\n', 'unknown keys: colour'),
        (MINIMAL.replace('threshold = 3', 'threshold = -1'), 'threshold'),
        (MINIMAL.replace('threshold = 3', 'threshold = true'), 'threshold'),
        (MINIMAL.replace('threshold = 3', 'threshold = "8"'), 'threshold'),
        (MINIMAL.replace('repos = ["operator"]', 'repos = []'), '`repos` must not be empty'),
        (
            MINIMAL.replace('repos = ["operator"]', 'repos = ["operator", "operator"]'),
            'same name twice',
        ),
        (MINIMAL.replace('reviewers = ["a"]', 'reviewers = []'), 'reviewers` must not be empty'),
        (MINIMAL.replace('reviewers = ["a"]', 'reviewers = "a"'), 'list of non-empty strings'),
        (MINIMAL.replace('paths = ["**"]\n', ''), 'has no `paths`'),
        (MINIMAL + 'pick = "random"\n', '`pick` must be one of'),
        (MINIMAL + 'then = "elsewhere"\n', '`then` must be "repo"'),
        (MINIMAL + 'then = "repo"\npick = "least-loaded"\n', 'never falls through'),
        (MINIMAL + 'owner = "x"\n', 'rule 1 has unknown keys: owner'),
        (MINIMAL.replace('repo = "operator"', 'repo = "pebble"'), 'pebble, which is not in'),
        (MINIMAL.replace('repo = "operator"', 'repo = ["*", "operator"]'), 'mixes "*"'),
        (
            MINIMAL.replace('repo = "operator"', 'repo = "*"'),
            'no rule names operator',
        ),
        (
            MINIMAL.replace('[[rule]]', 'excluded = { operator = "no" }\n[[rule]]'),
            'both in `repos` and excluded',
        ),
        (
            MINIMAL.replace('[[rule]]', 'excluded = { charmlibs = "" }\n[[rule]]'),
            '`excluded` must map',
        ),
        (
            MINIMAL.replace('[[rule]]', 'excluded = { charmlibs = "own" }\n[[rule]]').replace(
                'repo = "operator"', 'repo = ["operator", "charmlibs"]'
            ),
            'charmlibs, which is excluded: own',
        ),
        ('threshold = 1\nrepos = ["x"]\n', 'at least one [[rule]]'),
    ],
)
def test_bad_tables_are_refused_with_a_reason(text: str, message: str):
    with pytest.raises(ConfigError, match=None) as excinfo:
        parse_config(text)
    assert message in str(excinfo.value)
