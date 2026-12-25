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


"""The rules: one approval, or two when a condition holds."""

from __future__ import annotations

import json
import re

import pytest
from conftest import fixture, make_pr

from charm_tech_code.review_tier import _config
from charm_tech_code.review_tier._rules import (
    added_dependencies,
    approvers,
    decide,
    package_names,
)

PYPROJECT = """\
[project]
name = "charmlint"
dependencies = ["pyyaml>=6.0"]

[dependency-groups]
dev = ["pytest>=9.0.3", "ruff==0.17.6", {include-group = "lint"}]
lint = ["ty==0.0.111"]
"""

LOCK = """\
version = 1
revision = 3

[[package]]
name = "charmlint"
version = "0.5.0"
source = {{ editable = "." }}
dependencies = [{deps}]

[[package]]
name = "pyyaml"
version = "{pyyaml}"
source = {{ registry = "https://pypi.org/simple" }}
{extra}"""

NEW_PACKAGE = """
[[package]]
name = "Typing_Extensions"
version = "4.15.0"
source = { registry = "https://pypi.org/simple" }
"""


def lock(pyyaml='6.0.2', deps='{ name = "pyyaml" }', extra=''):
    return LOCK.format(pyyaml=pyyaml, deps=deps, extra=extra)


# --- No condition holds ---


@pytest.mark.parametrize(
    'files',
    [
        # A rule, its tests and nothing else that is public.
        ['src/charmlint/_rules/status.py', 'tests/test_status.py'],
        ['src/charmlint/_linter.py', 'src/charmlint/_ast.py'],
        ['README.md', 'docs/corpus.md', 'AGENTS.md'],
        ['.github/workflows/ci.yaml', '.github/workflows/zizmor.yaml'],
        # The SBOM project's lock changes on every bump, so it is excluded.
        ['.github/sbom/uv.lock'],
    ],
)
def test_no_condition(config, files):
    decision = decide(make_pr(files, lines=2000), config)
    assert decision.required == 1
    assert 'No second-review condition holds' in decision.reason


def test_small_outside_pr(config):
    decision = decide(make_pr(['tests/test_x.py'], author='someone', lines=299), config)
    assert decision.required == 1


# --- Each condition on its own ---


@pytest.mark.parametrize(
    'path',
    [
        'src/charmlint/_cli.py',
        'src/charmlint/__main__.py',
        'src/charmlint/_config.py',
        'src/charmlint/_selectors.py',
        'src/charmlint/_noqa.py',
        'src/charmlint/_rules/_base.py',
        'docs/rules.md',
    ],
)
def test_public_api(config, path):
    decision = decide(make_pr([path, 'tests/test_cli.py']), config)
    assert decision.required == 2
    assert decision.reason == (
        "It changes charmlint's public API: its command-line interface, rule IDs or"
        f' configuration format (`public-api`): `{path}`.'
    )


@pytest.mark.parametrize(
    'path',
    [
        '.github/workflows/publish.yaml',
        '.github/workflows/propose-release.yaml',
        '.github/workflows/create-draft-release.yaml',
        '.github/release/propose-release-version.py',
        '.github/sbom/pyproject.toml',
    ],
)
def test_release(config, path):
    decision = decide(make_pr([path]), config)
    assert decision.required == 2
    assert decision.reason == f'It changes a release workflow or packaging (`release`): `{path}`.'


def test_rename_counts_where_the_file_came_from(config):
    decision = decide(make_pr([('src/charmlint/_cli2.py', 'src/charmlint/_cli.py')]), config)
    assert decision.required == 2
    assert '`src/charmlint/_cli.py`' in decision.reason


def test_many_paths_are_shortened(config):
    files = [f'.github/release/{i}.py' for i in range(7)]
    decision = decide(make_pr(files), config)
    assert '`.github/release/4.py` and 2 more.' in decision.reason


def test_new_dependency_in_pyproject(config):
    head = PYPROJECT.replace('"pyyaml>=6.0"', '"pyyaml>=6.0", "Rich[jupyter]>=13"')
    pr = make_pr(
        ['pyproject.toml'], base={'pyproject.toml': PYPROJECT}, head={'pyproject.toml': head}
    )
    decision = decide(pr, config)
    assert decision.required == 2
    assert decision.reason == 'A new dependency: `pyproject.toml` adds `rich`.'


def test_new_dependency_in_lock(config):
    base = lock()
    head = lock(deps='{ name = "pyyaml" }, { name = "typing-extensions" }', extra=NEW_PACKAGE)
    pr = make_pr(['uv.lock'], base={'uv.lock': base}, head={'uv.lock': head})
    decision = decide(pr, config)
    assert decision.required == 2
    assert decision.reason == 'A new dependency: `uv.lock` adds `typing-extensions`.'


def test_version_bump_is_not_a_new_dependency(config):
    base_pyproject, head_pyproject = PYPROJECT, PYPROJECT.replace('0.17.6', '0.17.7')
    pr = make_pr(
        ['pyproject.toml', 'uv.lock'],
        author='dependabot[bot]',
        base={'pyproject.toml': base_pyproject, 'uv.lock': lock()},
        head={'pyproject.toml': head_pyproject, 'uv.lock': lock(pyyaml='6.0.3')},
    )
    assert decide(pr, config).required == 1


def test_moving_a_dependency_between_groups_is_not_new(config):
    head = PYPROJECT.replace('"pytest>=9.0.3", ', '').replace('lint = [', 'lint = ["pytest>=9",')
    pr = make_pr(
        ['pyproject.toml'], base={'pyproject.toml': PYPROJECT}, head={'pyproject.toml': head}
    )
    assert decide(pr, config).required == 1


@pytest.mark.parametrize(
    ('path', 'text'),
    [
        ('.github/agent/hyrum-requirements.txt', 'hyrum==1.0.0\n'),
        ('.github/agent/package.json', '{"dependencies": {"pi": "1.5.0"}}'),
    ],
)
def test_removed_dependency_file_adds_nothing(config, path, text):
    pr = make_pr([path], base={path: text}, head={})
    assert decide(pr, config).required == 1


def test_new_dependency_file(config):
    path = '.github/agent/hyrum-requirements.txt'
    pr = make_pr([path], head={path: 'hyrum==1.0.0 \\\n    --hash=sha256:00\n'})
    assert decide(pr, config).reason == f'A new dependency: `{path}` adds `hyrum`.'


def test_dependency_file_in_a_new_directory(config):
    # charmlint's PRs #1 and #2 added dependencies in python/pyproject.toml,
    # before the project moved to the root.
    path = 'python/pyproject.toml'
    decision = decide(make_pr([path], head={path: PYPROJECT}), config)
    assert decision.reason == (
        f'A new dependency: `{path}` adds `pytest`, `pyyaml`, `ruff`, `ty`.'
    )


PYPI = '{ registry = "https://pypi.org/simple" }'


def test_new_source_in_lock(config):
    """Moving a package to another source counts, even with the same name and version."""
    url = 'https://github.com/someone/ruff?rev=main#abc123'
    base = f'[[package]]\nname = "ruff"\nversion = "1"\nsource = {PYPI}\n'
    head = base.replace(PYPI, f'{{ git = "{url}" }}')
    pr = make_pr(['uv.lock'], base={'uv.lock': base}, head={'uv.lock': head})
    assert decide(pr, config).reason == f'A new dependency: `uv.lock` adds `ruff from {url}`.'
    # Moving it back to PyPI isn't an addition.
    pr = make_pr(['uv.lock'], base={'uv.lock': head}, head={'uv.lock': base})
    assert decide(pr, config).required == 1


def test_new_commit_in_lock(config):
    """A new commit from the same git repository counts, since it could be from a fork."""
    url = 'https://github.com/canonical/operator?branch=main'
    base = f'[[package]]\nname = "ops"\nversion = "1"\nsource = {{ git = "{url}#abc123" }}\n'
    head = base.replace('abc123', 'def456')
    pr = make_pr(['uv.lock'], base={'uv.lock': base}, head={'uv.lock': head})
    decision = decide(pr, config)
    assert decision.required == 2
    assert decision.reason == f'A new dependency: `uv.lock` adds `ops from {url}#def456`.'


def test_the_project_itself_has_no_source(config):
    base = '[[package]]\nname = "charmlint"\nsource = { virtual = "." }\n'
    head = base.replace('virtual', 'editable')
    pr = make_pr(['uv.lock'], base={'uv.lock': base}, head={'uv.lock': head})
    assert decide(pr, config).required == 1


@pytest.mark.parametrize('name', ['ruff', 'ruff[extra]'])
def test_new_source_in_a_requirements_file(config, name):
    path = 'requirements.txt'
    line = f'{name} @ git+https://github.com/someone/ruff'
    pr = make_pr([path], base={path: 'ruff==1\n'}, head={path: f'{line}\n'})
    assert decide(pr, config).reason == f'A new dependency: `{path}` adds `{line}`.'
    pr = make_pr([path], base={path: f'{line}\n'}, head={path: f'{line}\nb==1\n'})
    assert decide(pr, config).reason == f'A new dependency: `{path}` adds `b`.'


def test_poetry_is_unreadable(config):
    path = 'pyproject.toml'
    base = '[tool.poetry.dependencies]\nops = "^3"\n'
    pr = make_pr([path], base={path: base}, head={path: f'{base}requests = "^2"\n'})
    decision = decide(pr, config)
    assert decision.required == 2
    assert 'its packages could not be read (it uses Poetry)' in decision.reason


def test_renamed_dependency_file(config):
    # charmlint's PR #86 moved python/pyproject.toml to the root.
    old, new = 'python/pyproject.toml', 'pyproject.toml'
    pr = make_pr([(new, old)], base={old: PYPROJECT}, head={new: PYPROJECT})
    assert decide(pr, config).required == 1


def test_renamed_dependency_file_that_adds_a_package(config):
    old, new = 'requirements-dev.txt', 'dev/requirements.txt'
    pr = make_pr([(new, old)], base={old: 'a==1\n'}, head={new: 'a==1\nb==1\n'})
    assert decide(pr, config).reason == f'A new dependency: `{new}` adds `b`.'


def test_file_renamed_to_a_dependency_file(config):
    """Packages in a file that wasn't a dependency file are new ones."""
    old, new = 'notes.txt', 'requirements.txt'
    pr = make_pr([(new, old)], base={old: 'a==1\n'}, head={new: 'a==1\n'})
    assert decide(pr, config).reason == f'A new dependency: `{new}` adds `a`.'


def test_unreadable_dependency_file(config):
    pr = make_pr(['uv.lock'], base={'uv.lock': lock()}, head={'uv.lock': 'not = [toml'})
    decision = decide(pr, config)
    assert decision.required == 2
    assert '`uv.lock` changed, and its packages could not be read' in decision.reason


@pytest.mark.parametrize('author', ['someone-else', 'dependabot[bot]', 'prints-charming-bot'])
def test_outside_author_over_the_limit(config, author):
    assert decide(make_pr(author=author, lines=299), config).required == 1
    decision = decide(make_pr(author=author, lines=300), config)
    assert decision.required == 2
    assert decision.reason == (
        f'@{author} is not on the team list in `.github/review-tier.toml`, and 300 lines'
        ' changed (the limit is 300).'
    )


def test_team_author_over_the_limit(config):
    assert decide(make_pr(author='MattPatchava', lines=5000), config).required == 1


def test_outside_authors_can_be_turned_off(config):
    text = fixture('review-tier-charmlint.toml').replace(
        'outside-authors = true', 'outside-authors = false'
    )
    assert decide(make_pr(author='someone', lines=5000), _config.parse(text)).required == 1


def test_full_review_label_is_sticky(config):
    decision = decide(make_pr(['README.md'], labels={'full-review'}), config)
    assert decision.required == 2
    assert decision.reason == (
        'The `full-review` label has been added to this PR (and stays counted if removed).'
    )
    assert decide(make_pr(['README.md'], labels={'docs'}), config).required == 1


def test_incomplete_pr(config):
    pr = make_pr()
    pr.incomplete = 'GitHub lists only 250 of the 300 commits'
    decision = decide(pr, config)
    assert decision.required == 2
    assert decision.reason == 'GitHub lists only 250 of the 300 commits.'


# --- Several conditions at once ---


def test_several_conditions(config):
    head = PYPROJECT.replace('"pyyaml>=6.0"', '"pyyaml>=6.0", "click"')
    pr = make_pr(
        [
            'src/charmlint/_cli.py',
            'docs/rules.md',
            '.github/workflows/publish.yaml',
            'pyproject.toml',
        ],
        author='stranger',
        lines=900,
        labels={'full-review'},
        base={'pyproject.toml': PYPROJECT},
        head={'pyproject.toml': head},
    )
    decision = decide(pr, config)
    assert decision.required == 2
    assert decision.reason == (
        'The `full-review` label has been added to this PR (and stays counted if removed).'
        " It changes charmlint's public API: its command-line interface, rule IDs or"
        ' configuration format (`public-api`): `docs/rules.md`, `src/charmlint/_cli.py`.'
        ' It changes a release workflow or packaging (`release`):'
        ' `.github/workflows/publish.yaml`.'
        ' A new dependency: `pyproject.toml` adds `click`.'
        ' @stranger is not on the team list in `.github/review-tier.toml`, and 900 lines'
        ' changed (the limit is 300).'
    )


# --- Reading dependency files ---


def test_package_names_pyproject():
    text = PYPROJECT + '[build-system]\nrequires = ["hatchling"]\n'
    text += (
        '[project.optional-dependencies]\nfast = ["Ruamel.YAML>=0.18; python_version<\'3.13\'"]\n'
    )
    text += '[tool.uv]\ndev-dependencies = ["coverage[toml]"]\n'
    assert package_names('pyproject.toml', text) == {
        'pyyaml',
        'pytest',
        'ruff',
        'ty',
        'hatchling',
        'ruamel-yaml',
        'coverage',
    }


def test_package_names_requirements():
    text = (
        '# A comment.\n\n'
        'hyrum==1.0.0 \\\n    --hash=sha256:00\n'
        'packaging==26.4  # via hyrum\n'
        'Typing_Extensions\n'
        'ops[testing] ; python_version > "3.10"\n'
        'jubilant @ git+https://github.com/canonical/jubilant@abc\n'
        'pytest == 9 --hash=sha256:00\n'
    )
    assert package_names('.github/agent/hyrum-requirements.txt', text) == {
        'hyrum',
        'packaging',
        'typing-extensions',
        'ops',
        'jubilant',
        'jubilant @ git+https://github.com/canonical/jubilant@abc',
        'pytest',
    }


@pytest.mark.parametrize(
    'line',
    [
        'git+https://github.com/someone/x',
        '-e git+https://github.com/someone/x#egg=x',
        'https://example.com/x.whl',
        './local/x',
        'local/x',
        '-r other.txt',
        '--extra-index-url https://example.com/simple',
    ],
)
def test_requirements_line_without_a_plain_name(config, line):
    """A line that isn't a plain requirement is an entry of its own."""
    path = 'requirements.txt'
    base = 'hyrum==1.0.0\ngit+https://github.com/a/b\n'
    added = make_pr([path], base={path: base}, head={path: f'{base}{line}  # Why.\n'})
    assert decide(added, config).reason == f'A new dependency: `{path}` adds `{line}`.'
    # A bump of something else in a file that already has the line isn't an addition.
    before = f'{base}{line}\n'
    bumped = before.replace('1.0.0', '1.0.1')
    assert decide(make_pr([path], base={path: before}, head={path: bumped}), config).required == 1


def test_package_names_npm():
    package = {'dependencies': {'@scope/pi': '1.5.0'}, 'devDependencies': {'tsx': '4'}}
    assert package_names('pi/package.json', json.dumps(package)) == {'@scope/pi', 'tsx'}
    lock_text = json.dumps({
        'packages': {'': {}, 'node_modules/a': {}, 'node_modules/a/node_modules/@s/b': {}}
    })
    assert package_names('pi/package-lock.json', lock_text) == {'a', '@s/b'}


def test_package_names_unknown_kind():
    with pytest.raises(ValueError, match='not a dependency file'):
        package_names('Cargo.toml', '')


def test_dependency_files_not_listed_are_ignored():
    pr = make_pr(['uv.lock'], base={'uv.lock': lock()}, head={'uv.lock': lock(extra=NEW_PACKAGE)})
    assert added_dependencies(pr, ['pyproject.toml']) == []
    assert added_dependencies(pr, ['uv.lock']) == ['`uv.lock` adds `typing-extensions`']


# --- Configuration ---


def test_parse(config):
    assert config.line_limit == 300
    assert 'mattpatchava' in config.team
    assert config.reviewers == config.team
    assert [r.name for r in config.path_rules] == ['public-api', 'release', 'review-rules']
    assert config.path_rules[1].paths_except == ('.github/sbom/uv.lock',)
    assert '*uv.lock' in config.dependency_files
    assert config.outside_authors
    assert config.label == 'full-review'


def test_parse_defaults():
    config = _config.parse('line-limit = 100\nteam = ["a"]\n[second-review]\n')
    assert config == _config.Config(
        team=frozenset({'a'}),
        reviewers=frozenset({'a'}),
        line_limit=100,
        path_rules=(),
        dependency_files=(),
        outside_authors=True,
        label='full-review',
    )


def test_reviewers_default_to_team():
    text = 'reviewers = ["Someone"]\n' + fixture('review-tier-charmlint.toml')
    assert _config.parse(text).reviewers == {'someone'}


def test_team_can_be_empty_if_there_are_reviewers():
    # Every author then counts as outside the team.
    config = _config.parse('line-limit = 1\nteam = []\nreviewers = ["a"]\n[second-review]\n')
    assert config.team == frozenset()
    assert config.reviewers == {'a'}


BASE = 'line-limit = 100\nteam = ["a"]\n'


@pytest.mark.parametrize(
    ('text', 'words'),
    [
        (BASE, "missing the 'second-review' key"),
        ('team = ["a"]\n[second-review]\n', "missing the 'line-limit' key"),
        ('line-limit = 100\n[second-review]\n', "missing the 'team' key"),
        (BASE + '[second-review]\noutside-author = true\n', "unknown key 'outside-author'"),
        (BASE + '[second-review]\noutside-authors = "yes"\n', 'must be true or false'),
        (
            BASE + '[second-review.paths.api]\npaths = ["x"]\n',
            "[second-review.paths.api] is missing the 'reason' key",
        ),
        (
            BASE + '[second-review.paths.api]\nreason = "r"\n',
            "[second-review.paths.api] is missing the 'paths' key",
        ),
        (BASE + '[second-review.paths.api]\nreason = "r"\npaths = []\n', 'has no paths'),
        (
            BASE
            + '[second-review.paths.api]\nreason = "r"\npaths = ["x"]\nexcept = []\nglob = 1\n',
            "[second-review.paths.api] has an unknown key 'glob'",
        ),
        # A string would otherwise be read as a list of its letters.
        (
            BASE + '[second-review]\ndependency-files = "uv.lock"\n',
            '[second-review]: `dependency-files` must be a list of strings',
        ),
        (
            BASE + '[second-review.paths.api]\nreason = "r"\npaths = "src/*"\n',
            '[second-review.paths.api]: `paths` must be a list of strings',
        ),
        (
            BASE + '[second-review.paths.api]\nreason = "r"\npaths = ["x"]\nexcept = "y"\n',
            '[second-review.paths.api]: `except` must be a list of strings',
        ),
        ('line-limit = 1\nteam = "a"\n[second-review]\n', '`team` must be a list of strings'),
        ('line-limit = 1\nteam = [1]\n[second-review]\n', '`team` must be a list of strings'),
        ('reviewers = "a"\n' + BASE + '[second-review]\n', '`reviewers` must be a list'),
        ('label = ["a"]\n' + BASE + '[second-review]\n', '`label` must be a string'),
        ('lable = "a"\n' + BASE + '[second-review]\n', "unknown key 'lable'"),
        (BASE + 'second-review = true\n', '[second-review] must be a table'),
        (BASE + '[second-review]\npaths = ["x"]\n', '[second-review.paths] must be a table'),
        (
            BASE + '[second-review.paths]\napi = ["x"]\n',
            '[second-review.paths.api] must be a table',
        ),
        ('line-limit = 1\nteam = []\n[second-review]\n', 'has no reviewers'),
        ('reviewers = []\n' + BASE + '[second-review]\n', 'has no reviewers'),
        ('not = [toml', 'is not valid TOML'),
    ],
)
def test_parse_errors(text, words):
    with pytest.raises(SystemExit, match=re.escape(words)):
        _config.parse(text)


@pytest.mark.parametrize('value', ['"300"', '"abc"', '299.9', 'true', '-1'])
def test_line_limit_must_be_a_whole_number(value):
    text = f'line-limit = {value}\nteam = ["a"]\n[second-review]\n'
    with pytest.raises(SystemExit, match='`line-limit` must be a whole number'):
        _config.parse(text)


def test_missing_key_names_the_file():
    text = fixture('review-tier-charmlint.toml').replace('line-limit = 300\n', '')
    with pytest.raises(SystemExit, match=r"review-tier\.toml is missing the 'line-limit' key"):
        _config.parse(text)


# --- Approvals ---


def review(login, state, kind='User'):
    return {'user': {'login': login, 'type': kind}, 'state': state}


@pytest.mark.parametrize(
    ('reviews', 'expected'),
    [
        ([review('a', 'APPROVED')], ['a']),
        ([review('a', 'APPROVED'), review('a', 'APPROVED')], ['a']),
        ([review('a', 'APPROVED'), review('a', 'COMMENTED')], ['a']),
        ([review('a', 'APPROVED'), review('a', 'CHANGES_REQUESTED')], []),
        ([review('a', 'DISMISSED')], []),
        ([review('a', 'APPROVED'), review('a', 'DISMISSED')], []),
        ([review('a', 'CHANGES_REQUESTED'), review('a', 'APPROVED')], ['a']),
        ([review('a', 'APPROVED'), review('b', 'APPROVED')], ['a', 'b']),
        ([review('A', 'APPROVED')], ['A']),
        # Anyone can approve a PR on a public repository, but only reviewers count.
        ([review('a', 'APPROVED'), review('stranger', 'APPROVED')], ['a']),
        ([review('author', 'APPROVED')], []),
        ([review('copilot', 'APPROVED', 'Bot')], []),
        ([{'user': None, 'state': 'APPROVED'}], []),
    ],
)
def test_approvers(reviews, expected):
    assert approvers(reviews, 'author', frozenset({'a', 'b', 'author', 'copilot'})) == expected
