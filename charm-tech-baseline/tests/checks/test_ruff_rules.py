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

"""Ruff rules: ANN201, ANN202 and BLE001 on, ANN204 off."""

from __future__ import annotations

import sys
import textwrap

import pytest

pytestmark = pytest.mark.skipif(
    sys.version_info < (3, 11), reason='the check needs tomllib to read the config'
)


def _pyproject(lint: str, table: str = 'tool.ruff.lint') -> str:
    return f'[project]\nname = "x"\n\n[{table}]\n' + textwrap.dedent(lint)


def test_pass_with_codes(run_check):
    config = _pyproject('select = ["E", "ANN201", "ANN202", "BLE001"]\n')
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'pass'
    assert r['evidence']['config'] == 'pyproject.toml'


def test_pass_with_names(run_check):
    config = _pyproject("""\
        select = [
            "F",
            "missing-return-type-public-function",  # ANN201
            "missing-return-type-private-function",  # ANN202
            "blind-except",  # BLE001
        ]
        """)
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'pass'


def test_pass_with_the_old_ann201_name(run_check):
    config = _pyproject(
        'select = ["missing-return-type-undocumented-public-function", "ANN202", "BLE"]\n'
    )
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'pass'


def test_pass_with_prefix_and_ann204_ignored(run_check):
    config = _pyproject("""\
        select = ["ANN", "BLE"]
        ignore = ["missing-return-type-special-method"]
        """)
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'pass'


def test_fail_when_ann_prefix_turns_on_ann204(run_check):
    config = _pyproject('select = ["ANN", "BLE001"]\n')
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'fail'
    assert r['evidence']['missing'] == []
    assert r['evidence']['unwanted'] == ['ANN204']


def test_fail_when_rules_are_missing(run_check):
    config = _pyproject('select = ["E", "F", "A", "B"]\n')
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'fail'
    # `A` and `B` are other linters, not prefixes of ANN or BLE.
    assert r['evidence']['missing'] == ['ANN201', 'ANN202', 'BLE001']
    assert 'Ruff rules' in r['remediation']['human_review']


def test_extend_select_counts(run_check):
    config = _pyproject("""\
        select = ["E"]
        extend-select = ["ANN201", "ANN202", "BLE001"]
        """)
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'pass'


def test_less_specific_ignore_loses(run_check):
    config = _pyproject("""\
        select = ["ANN201", "ANN202", "BLE001"]
        ignore = ["ANN"]
        """)
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'pass'


def test_more_specific_ignore_wins(run_check):
    config = _pyproject("""\
        select = ["ANN", "BLE"]
        extend-ignore = ["ANN2"]
        """)
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'fail'
    assert r['evidence']['missing'] == ['ANN201', 'ANN202']
    assert r['evidence']['unwanted'] == []


def test_ignore_wins_a_tie(run_check):
    config = _pyproject("""\
        select = ["ANN201", "ANN202", "BLE001"]
        ignore = ["blind-except"]
        """)
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'fail'
    assert r['evidence']['missing'] == ['BLE001']


def test_all_with_ignores(run_check):
    config = _pyproject("""\
        select = ["ALL"]
        ignore = ["ANN204"]
        """)
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'pass'


def test_legacy_top_level_select(run_check):
    config = _pyproject('select = ["ANN201", "ANN202", "BLE001"]\n', table='tool.ruff')
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': config})
    assert r['status'] == 'pass'


def test_ruff_toml_wins_over_pyproject(run_check):
    files = {
        'pyproject.toml': _pyproject('select = ["ANN201", "ANN202", "BLE001"]\n'),
        'ruff.toml': '[lint]\nselect = ["E"]\n',
    }
    r = run_check('ruff-rules', 'canonical', files)
    assert r['status'] == 'fail'
    assert r['evidence']['config'] == 'ruff.toml'


def test_dot_ruff_toml(run_check):
    files = {'.ruff.toml': '[lint]\nselect = ["ANN201", "ANN202", "BLE001"]\n'}
    r = run_check('ruff-rules', 'canonical', files)
    assert r['status'] == 'pass'
    assert r['evidence']['config'] == '.ruff.toml'


def test_fail_without_ruff_config(run_check):
    r = run_check('ruff-rules', 'canonical', {'pyproject.toml': '[project]\nname = "x"\n'})
    assert r['status'] == 'fail'
    assert r['evidence']['config'] is None


def test_na_without_python(run_check):
    r = run_check('ruff-rules', 'product', {'go.mod': 'module example.com/x\n'})
    assert r['status'] == 'na'


def test_na_for_personal_tier(run_check):
    r = run_check('ruff-rules', 'personal', {'pyproject.toml': _pyproject('select = ["E"]\n')})
    assert r['status'] == 'na'
