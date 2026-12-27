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


"""The style itself, run through the real Vale on short snippets.

Each rule has text it should flag and text it should leave alone. The three
error-level rules, which fail a pull request, get more of each, including
the ways out the failure message offers: code format and `{vale-ignore}`.
"""

from __future__ import annotations

import pathlib

import pytest

from charm_tech_code.docs_lint._vale import CONFIG, run_vale

ERROR_RULES = {'CharmTech.Latin', 'CharmTech.ProductNames', 'CharmTech.LinkText'}


def _checks(tmp_path: pathlib.Path, text: str, suffix: str = '.md') -> set[str]:
    name = f'snippet{suffix}'
    (tmp_path / name).write_text(text, encoding='utf-8')
    return {a.check for a in run_vale([name], cwd=tmp_path)}


HITS = [
    ('CharmTech.Latin', 'Pick a backend, e.g. LXD.\n'),
    ('CharmTech.Latin', 'Pick a backend, i.e. the default one.\n'),
    ('CharmTech.Latin', 'Logs, metrics, etc.\n'),
    ('CharmTech.Latin', 'Connect via SSH.\n'),
    ('CharmTech.Latin', '# Holistic vs delta charms\n'),
    ('CharmTech.ProductNames', 'Install juju first.\n'),
    ('CharmTech.ProductNames', 'Publish it on Github.\n'),
    ('CharmTech.ProductNames', 'Upload the charm to CharmHub.\n'),
    ('CharmTech.ProductNames', 'Write the config in yaml.\n'),
    ('CharmTech.LinkText', 'Read more [here](https://example.com).\n'),
    ('CharmTech.LinkText', 'The code is on [this branch](https://example.com).\n'),
    ('CharmTech.Dashes', 'Run the tests -- then push.\n'),
    ('CharmTech.Dashes', 'Run the tests\u2014then push.\n'),
    ('CharmTech.NoteThat', 'Note that the hook runs once.\n'),
    ('CharmTech.OpsName', 'Install ops first.\n'),
    ('CharmTech.OpsName', 'Then upgrade ops.\n'),
    ('CharmTech.ProductNames', 'Then bootstrap juju.\n'),
    ('CharmTech.British', 'The default behavior changes.\n'),
    ('CharmTech.SeeLinks', 'For more information, see the guide.\n'),
    ('CharmTech.Filler', 'Simply run the tests.\n'),
    ('CharmTech.SmartQuotes', 'It\u2019s ready.\n'),
    ('CharmTech.Latin', '> Pick a backend, e.g. LXD.\n'),
    ('CharmTech.NoteThat', '> Note that the hook runs once.\n'),
]

MISSES = [
    ('CharmTech.Latin', 'Pick a backend, for example LXD.\n'),
    ('CharmTech.Latin', 'Search for `via` in the logs.\n'),
    ('CharmTech.Latin', 'Search for {vale-ignore}`via` in the logs.\n'),
    ('CharmTech.Latin', 'Open the project in VS Code.\n'),
    ('CharmTech.Latin', 'Connect with SSH.\n'),
    ('CharmTech.Latin', 'Edit /etc/hosts first.\n'),
    ('CharmTech.ProductNames', 'Install Juju first, then run `juju status`.\n'),
    ('CharmTech.ProductNames', 'The old client was python-libjuju.\n'),
    ('CharmTech.ProductNames', 'Publish it on GitHub.\n'),
    ('CharmTech.ProductNames', 'Edit charmcraft.yaml, then open github.com.\n'),
    ('CharmTech.OpsName', 'Import ops.testing first.\n'),
    ('CharmTech.ProductNames', 'Upload the charm to Charmhub.\n'),
    ('CharmTech.LinkText', 'Read the [Juju docs](https://example.com).\n'),
    ('CharmTech.LinkText', 'See [how to manage this charm](https://example.com).\n'),
    ('CharmTech.Dashes', '- `term` -- What the term means.\n'),
    ('CharmTech.Dashes', 'Run the tests. Then push.\n'),
    ('CharmTech.NoteThat', 'The hook runs once.\n'),
    ('CharmTech.OpsName', 'Install Ops first, with `pip install ops`.\n'),
    ('CharmTech.British', 'The default behaviour changes.\n'),
    ('CharmTech.SeeLinks', 'See the guide.\n'),
    ('CharmTech.SeeLinks', 'For guidance on running the tests, see:\n\n- [Testing](https://x)\n'),
    ('CharmTech.Filler', 'Run the tests.\n'),
    ('CharmTech.SmartQuotes', "It's ready.\n"),
]


@pytest.mark.usefixtures('vale_binary')
@pytest.mark.parametrize(('rule', 'text'), HITS)
def test_rule_flags(tmp_path: pathlib.Path, rule: str, text: str):
    assert rule in _checks(tmp_path, text)


@pytest.mark.usefixtures('vale_binary')
@pytest.mark.parametrize(('rule', 'text'), MISSES)
def test_rule_leaves_alone(tmp_path: pathlib.Path, rule: str, text: str):
    assert rule not in _checks(tmp_path, text)


@pytest.mark.usefixtures('vale_binary')
def test_code_blocks_are_not_checked(tmp_path: pathlib.Path):
    text = '# Install\n\n```text\njuju deploy e.g. via here\n```\n'
    assert _checks(tmp_path, text) == set()


@pytest.mark.usefixtures('vale_binary')
def test_rest(tmp_path: pathlib.Path):
    hit = 'Title\n=====\n\nConnect via SSH. Read `here <https://example.com>`_.\n'
    assert _checks(tmp_path, hit, '.rst') >= {'CharmTech.Latin', 'CharmTech.LinkText'}
    miss = 'Title\n=====\n\nConnect with :vale-ignore:`via` SSH, or ``via`` a proxy.\n'
    assert _checks(tmp_path, miss, '.rst') == set()


def test_error_level_rules_are_the_three_that_fail():
    styles = CONFIG.parent / 'CharmTech'
    levels = {
        f'CharmTech.{p.stem}': next(
            line.split(':', 1)[1].strip()
            for line in p.read_text().splitlines()
            if line.startswith('level:')
        )
        for p in styles.glob('*.yml')
    }
    assert len(levels) == 10
    assert {rule for rule, level in levels.items() if level == 'error'} == ERROR_RULES


LINK_TEXT_SHIELDED = [
    'Write `[here](https://example.com)` to show the pattern.\n',
    '```markdown\nSee [here](https://example.com).\n```\n',
    '~~~\nSee [here](https://example.com).\n~~~\n',
    ':::{code-block} markdown\nSee [here](https://example.com).\n:::\n',
    '<!-- vale off -->\nSee [here](https://example.com).\n<!-- vale on -->\n',
    '<!-- vale CharmTech.LinkText = NO -->\nSee [here](https://example.com).\n'
    '<!-- vale CharmTech.LinkText = YES -->\n',
]


@pytest.mark.usefixtures('vale_binary')
@pytest.mark.parametrize('text', LINK_TEXT_SHIELDED)
def test_link_text_is_not_checked_in_code_or_ignored_text(tmp_path: pathlib.Path, text: str):
    assert 'CharmTech.LinkText' not in _checks(tmp_path, f'# Links\n\n{text}')


@pytest.mark.usefixtures('vale_binary')
def test_link_text_is_still_checked_beside_code(tmp_path: pathlib.Path):
    text = (
        '# Links\n\n'
        '```text\nexample\n```\n\n'
        'Use `code`, then see [here](https://example.com).\n\n'
        '<!-- vale off -->\nIgnored.\n<!-- vale on -->\n\n'
        '```{note}\nSee [here](https://example.com).\n```\n'
    )
    path = tmp_path / 'snippet.md'
    path.write_text(text, encoding='utf-8')
    alerts = run_vale(['snippet.md'], cwd=tmp_path)
    lines = {a.line for a in alerts if a.check == 'CharmTech.LinkText'}
    assert lines == {7, 14}


@pytest.mark.usefixtures('vale_binary')
@pytest.mark.parametrize(
    'text',
    [
        '```x``` is a code span.\n',
        '- ```\n  example\n  ```\n',
        '1. ```text\n   example\n   ```\n',
        '<!-- Hidden.\n\n```text\nexample\n``` -->\n',
    ],
)
def test_link_text_is_still_checked_after_code(tmp_path: pathlib.Path, text: str):
    text = f'# Links\n\n{text}\nSee [here](https://example.com).\n'
    assert 'CharmTech.LinkText' in _checks(tmp_path, text)


@pytest.mark.usefixtures('vale_binary')
@pytest.mark.parametrize(
    'text',
    [
        '- Item\n  - ```text\n    example\n    ```\n',
        '10. ```text\n    example\n    ```\n',
        '<!-- Hidden.\n\n```text\nexample\n``` -->\n',
        '<!-- ```text\nexample\n``` -->\n',
        '<!-- ~~~\nexample\n~~~ -->\n',
        '```html <!-- example -->\n<p>code</p>\n```\n',
    ],
)
def test_link_text_is_still_checked_between_fences(tmp_path: pathlib.Path, text: str):
    """If the end of the first fence were missed, it would run on to the second."""
    fence = '~~~' if '~~~' in text else '```'
    text = f'# Links\n\n{text}\nSee [here](x).\n\n{fence}text\nexample\n{fence}\n'
    assert 'CharmTech.LinkText' in _checks(tmp_path, text)


@pytest.mark.usefixtures('vale_binary')
@pytest.mark.parametrize(
    'text',
    [
        '- ```markdown\n  See [here](https://example.com).\n  ```\n',
        '- Item\n  - ```markdown\n    See [here](https://example.com).\n    ```\n',
        '10. ```markdown\n    See [here](https://example.com).\n    ```\n',
    ],
)
def test_link_text_is_not_checked_in_a_fence_on_a_list_item_line(
    tmp_path: pathlib.Path, text: str
):
    assert 'CharmTech.LinkText' not in _checks(tmp_path, f'# Links\n\n{text}')


@pytest.mark.usefixtures('vale_binary')
def test_text_after_a_fence_that_never_closes_is_read_as_text(tmp_path: pathlib.Path):
    text = (
        '# Links\n\n'
        '```text\n'
        'Write `[here](x)` to show it.\n\n'
        '<!-- vale off -->\n\nSee [here](x).\n\n<!-- vale on -->\n\n'
        'See [here](y).\n'
    )
    path = tmp_path / 'snippet.md'
    path.write_text(text, encoding='utf-8')
    alerts = run_vale(['snippet.md'], cwd=tmp_path)
    assert {a.line for a in alerts if a.check == 'CharmTech.LinkText'} == {12}


@pytest.mark.usefixtures('vale_binary')
@pytest.mark.parametrize(
    ('text', 'expected'),
    [
        (':::{note}\nWrite `[here](x)` to show it.\n:::\n', set()),
        (':::{note}\n```markdown\nSee [here](x).\n```\n:::\n', set()),
        (
            ':::{note}\n<!-- vale off -->\n\nSee [here](x).\n\n<!-- vale on -->\n\n'
            'See [here](y).\n:::\n',
            {8},
        ),
        ('<!-- vale off -->\n\n:::{note}\nSee [here](x).\n:::\n\n<!-- vale on -->\n', set()),
        (
            '<!-- vale off -->\n\n:::{note}\nSee [here](x).\n\n<!-- vale on -->\n:::\n\n'
            'See [here](y).\n',
            {9},
        ),
    ],
)
def test_link_text_in_an_admonition_is_read_like_other_text(
    tmp_path: pathlib.Path, text: str, expected: set[int]
):
    path = tmp_path / 'snippet.md'
    path.write_text(text, encoding='utf-8')
    alerts = run_vale(['snippet.md'], cwd=tmp_path)
    assert {a.line for a in alerts if a.check == 'CharmTech.LinkText'} == expected


@pytest.mark.usefixtures('vale_binary')
def test_link_text_is_not_checked_in_rest_literals(tmp_path: pathlib.Path):
    text = (
        'Title\n=====\n\n'
        'Write ```here <https://example.com>`_`` to show it.\n\n'
        'For example::\n\n    Read `here <https://example.com>`_.\n\n'
        '.. code-block:: rst\n\n    Read `here <https://example.com>`_.\n\n'
        'Read `here <https://example.com>`_.\n'
    )
    path = tmp_path / 'snippet.rst'
    path.write_text(text, encoding='utf-8')
    alerts = run_vale(['snippet.rst'], cwd=tmp_path)
    lines = {a.line for a in alerts if a.check == 'CharmTech.LinkText'}
    assert lines == {14}
