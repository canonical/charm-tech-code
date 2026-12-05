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

"""Check: ruff enables ANN201, ANN202 and BLE001, and leaves ANN204 off.

Tier coverage: product, canonical.

Decision (2026-12-03, see references/decisions.md): every Python repo
requires return annotations on public and private functions (ANN201,
ANN202), with tests exempt through per-file-ignores, and flags a blind
`except Exception` (BLE001), with each deliberate catch-all suppressed
inline with a reason. ANN204 (`-> None` on `__init__` and the other special
methods) stays off.

Config: the one ruff itself would use at the repo root, found the way ruff
finds it: `.ruff.toml`, then `ruff.toml`, then a `pyproject.toml` that has
a `[tool.ruff]` table. Lint settings are read from `[lint]` (or
`[tool.ruff.lint]`), falling back to the legacy top-level keys for each key
the `lint` table doesn't set. `select`, `extend-select`, `ignore` and
`extend-ignore` are all read, and a selector can be `ALL`, a linter prefix
(`ANN`), a code prefix (`ANN2`), an exact code (`ANN201`), or a rule name
(`blind-except`, `missing-return-type-public-function`, and the name ANN201
had before ruff 0.17.5, `missing-return-type-undocumented-public-function`).

Precedence follows ruff's: selectors are applied from least to most
specific (`ALL`, then a linter, then longer and longer code prefixes, then
an exact code or name), and at each level a `select` is applied before an
`ignore`. So `ignore = ["ANN"]` turns ANN201 off, `select = ["ANN"]` with
`ignore = ["ANN204"]` leaves ANN204 off, and `select = ["ANN201"]` with
`ignore = ["ANN"]` leaves ANN201 on.

Simplifications, all deliberate:
- Only the repo root's config is read. A monorepo package with its own
  config (which ruff uses instead of the root one for that package's files)
  is not looked at.
- `extend = "..."` is not followed; it is reported in the evidence, so a
  person can look at the inherited config.
- `per-file-ignores` is not read: it is how tests are exempted, and a rule
  turned off for some files is still on.
- Command-line flags (`--select` in a Makefile or tox.ini) are not read.
- Unrecognised selectors are skipped rather than failing the check.

`na` when the repo has no Python: no `pyproject.toml`, `setup.py`,
`setup.cfg`, `requirements.txt`, ruff config, or `*.py` at the root (pebble
and concierge, for example).
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from typing import Any

from ..common import (
    EXIT_FAIL,
    EXIT_NA,
    EXIT_PASS,
    EXIT_UNKNOWN,
    cd_repo_root,
    emit_check,
    parse_tier,
    tier_applies,
)

CHECK_ID = 'ruff-rules'
APPLIES = 'product,canonical'

REQUIRED = ('ANN201', 'ANN202', 'BLE001')
FORBIDDEN = ('ANN204',)

# Rule names as the team's repos write them in `select` and `ignore`, for the
# rules this check cares about. Other names can't match these codes, so they
# don't need to be listed.
RULE_NAMES = {
    'missing-return-type-public-function': 'ANN201',
    # ANN201's name before ruff 0.17.5.
    'missing-return-type-undocumented-public-function': 'ANN201',
    'missing-return-type-private-function': 'ANN202',
    'missing-return-type-special-method': 'ANN204',
    'blind-except': 'BLE001',
}

# Specificity levels, least specific first.
_ALL = 0
_LINTER = 1
_RULE = 5

_CODE_RE = re.compile(r'^([A-Z]+)([0-9]*)$')

PYTHON_MARKERS = (
    'pyproject.toml',
    'setup.py',
    'setup.cfg',
    'requirements.txt',
    'ruff.toml',
    '.ruff.toml',
)

LINT_KEYS = ('select', 'extend-select', 'ignore', 'extend-ignore')


def _split_code(code: str) -> tuple[str, str]:
    m = _CODE_RE.match(code)
    assert m is not None
    return m.group(1), m.group(2)


def selector_match(selector: str, code: str) -> int | None:
    """Return the selector's specificity if it selects `code`, else None.

    A code prefix only matches within its own linter: `A` (flake8-builtins)
    does not select `ANN201`, and `B` (flake8-bugbear) does not select
    `BLE001`.
    """
    selector = selector.strip()
    if selector == 'ALL':
        return _ALL
    if selector in RULE_NAMES:
        return _RULE if RULE_NAMES[selector] == code else None
    m = _CODE_RE.match(selector)
    if m is None:
        return None
    letters, digits = m.groups()
    code_letters, code_digits = _split_code(code)
    if letters != code_letters or not code_digits.startswith(digits):
        return None
    if not digits:
        return _LINTER
    if digits == code_digits:
        return _RULE
    return _LINTER + len(digits)


def enabled(code: str, select: list[str], ignore: list[str]) -> bool:
    """Return whether `code` ends up enabled, with ruff's precedence.

    Selectors are applied from least to most specific, and at each level the
    selects go before the ignores, so a more specific selector wins and an
    ignore wins a tie.
    """
    changes: list[tuple[int, int, bool]] = []
    for selector in select:
        spec = selector_match(selector, code)
        if spec is not None:
            changes.append((spec, 0, True))
    for selector in ignore:
        spec = selector_match(selector, code)
        if spec is not None:
            changes.append((spec, 1, False))
    state = False
    for _, _, on in sorted(changes):
        state = on
    return state


def find_config() -> tuple[str, dict[str, Any]] | None:
    """Return the root ruff config ruff would use, and its ruff table.

    Raises ValueError when a config file can't be read or parsed.
    """
    import tomllib

    for name in ('.ruff.toml', 'ruff.toml', 'pyproject.toml'):
        path = Path(name)
        if not path.is_file():
            continue
        try:
            with path.open('rb') as f:
                doc = tomllib.load(f)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ValueError(f'could not parse {name}: {exc}') from exc
        if name != 'pyproject.toml':
            return name, doc
        ruff = (doc.get('tool') or {}).get('ruff')
        if isinstance(ruff, dict):
            return name, ruff
    return None


def lint_lists(table: dict[str, Any]) -> dict[str, list[str]]:
    """Return the four selector lists, preferring `lint` over the legacy top level."""
    lint = table.get('lint')
    if not isinstance(lint, dict):
        lint = {}
    lists: dict[str, list[str]] = {}
    for key in LINT_KEYS:
        value = lint.get(key, table.get(key))
        lists[key] = [v for v in value if isinstance(v, str)] if isinstance(value, list) else []
    return lists


def has_python() -> bool:
    """Return whether the repo root looks like a Python project."""
    return any(Path(m).is_file() for m in PYTHON_MARKERS) or any(Path('.').glob('*.py'))


def main() -> int:
    """Check the ruff rule selection, and return the exit code."""
    tier = parse_tier()
    if not tier_applies(APPLIES, tier):
        emit_check(CHECK_ID, 'na', f'Not applicable for tier {tier}.')
        return EXIT_NA

    cd_repo_root()

    if not has_python():
        emit_check(CHECK_ID, 'na', 'No Python project at the repo root.')
        return EXIT_NA

    if importlib.util.find_spec('tomllib') is None:
        emit_check(
            CHECK_ID,
            'unknown',
            'Cannot read the ruff config: tomllib needs Python 3.11 or later.',
            {'parser': False},
        )
        return EXIT_UNKNOWN

    try:
        found = find_config()
    except ValueError as exc:
        emit_check(CHECK_ID, 'unknown', f'Could not read the ruff config: {exc}', {})
        return EXIT_UNKNOWN

    remediation = {
        'kind': 'judgement',
        'human_review': (
            'Select ANN201, ANN202 and BLE001 in the ruff config (by name where the config '
            'uses names), exempt tests from ANN in per-file-ignores, and leave ANN204 off. '
            'Add a return annotation wherever one is missing, and suppress each deliberate '
            'catch-all inline with a reason. See decisions.md "Ruff rules".'
        ),
    }

    if found is None:
        emit_check(
            CHECK_ID,
            'fail',
            'No ruff config found (.ruff.toml, ruff.toml, or [tool.ruff] in pyproject.toml).',
            {'config': None, 'missing': list(REQUIRED), 'unwanted': []},
            remediation,
        )
        return EXIT_FAIL

    config, table = found
    lists = lint_lists(table)
    select = lists['select'] + lists['extend-select']
    ignore = lists['ignore'] + lists['extend-ignore']
    missing = [code for code in REQUIRED if not enabled(code, select, ignore)]
    unwanted = [code for code in FORBIDDEN if enabled(code, select, ignore)]
    evidence: dict[str, Any] = {'config': config, 'missing': missing, 'unwanted': unwanted}
    extend = table.get('extend')
    if extend is not None:
        evidence['extend_not_followed'] = extend

    if not missing and not unwanted:
        emit_check(
            CHECK_ID,
            'pass',
            f'{config} enables {", ".join(REQUIRED)} and leaves {", ".join(FORBIDDEN)} off.',
            evidence,
        )
        return EXIT_PASS

    problems: list[str] = []
    if missing:
        problems.append(f'does not enable {", ".join(missing)}')
    if unwanted:
        problems.append(f'enables {", ".join(unwanted)}, which stays off')
    emit_check(CHECK_ID, 'fail', f'{config} {" and ".join(problems)}.', evidence, remediation)
    return EXIT_FAIL


if __name__ == '__main__':
    sys.exit(main())
