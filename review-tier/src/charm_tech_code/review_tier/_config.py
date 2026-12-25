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


"""The per-repository configuration, read from the base branch."""

from __future__ import annotations

import dataclasses
import tomllib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

PATH = '.github/review-tier.toml'


@dataclasses.dataclass(frozen=True)
class PathRule:
    """A condition that holds when a changed path matches its globs."""

    name: str
    reason: str  # What the paths are, for the check's output.
    paths: tuple[str, ...]
    paths_except: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class Config:
    """Everything a repository says about when a PR needs a second approval."""

    team: frozenset[str]
    reviewers: frozenset[str]  # Whose approvals count.
    line_limit: int
    path_rules: tuple[PathRule, ...]
    # Files whose added packages ask for a second approval. The kind of file
    # (`uv.lock`, `pyproject.toml` or a requirements file) comes from its name.
    dependency_files: tuple[str, ...]
    # Whether a PR from an author not on the team list, at or over the line
    # limit, asks for a second approval.
    outside_authors: bool = True
    label: str = 'full-review'


_REQUIRED: Any = object()


class _Table:
    """A table from the file, whose getters check the type of each value.

    A mistake exits with an error that names the table and the key, because a
    value that's quietly misread could switch a condition off.
    """

    def __init__(self, value: Any, name: str, known: set[str]):
        self.where = f'{PATH}: [{name}]' if name else PATH
        if not isinstance(value, dict):
            raise SystemExit(f'{self.where} must be a table.')
        self.value = value
        unknown = sorted(set(value) - known)
        if unknown:
            raise SystemExit(f'{self.where} has an unknown key {unknown[0]!r}.')

    def _get(self, key: str, default: Any, ok: Callable[[Any], bool], kind: str) -> Any:
        if key not in self.value:
            if default is _REQUIRED:
                raise SystemExit(f'{self.where} is missing the {key!r} key.')
            return default
        if not ok(self.value[key]):
            raise SystemExit(f'{self.where}: `{key}` must be {kind}.')
        return self.value[key]

    def any(self, key: str, default: Any = _REQUIRED) -> Any:
        return self._get(key, default, lambda v: True, '')

    def string(self, key: str, default: Any = _REQUIRED) -> str:
        return self._get(key, default, lambda v: isinstance(v, str), 'a string')

    def strings(self, key: str, default: Any = _REQUIRED) -> tuple[str, ...]:
        def ok(value: Any) -> bool:
            return isinstance(value, list) and all(isinstance(item, str) for item in value)

        return tuple(self._get(key, default, ok, 'a list of strings'))

    def boolean(self, key: str, default: Any = _REQUIRED) -> bool:
        return self._get(key, default, lambda v: isinstance(v, bool), 'true or false')

    def whole_number(self, key: str, default: Any = _REQUIRED) -> int:
        # The type rather than isinstance, because True is an int.
        return self._get(key, default, lambda v: type(v) is int and v >= 0, 'a whole number')


def parse(text: str) -> Config:
    """Parse the TOML configuration file.

    A missing key is an error, not a default, except for `reviewers`, which is
    the team list if it isn't given, `label`, `dependency-files`,
    `outside-authors` and `except`. An unknown key, a value of the wrong type,
    or nobody whose approval could count, is an error too.
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise SystemExit(f'{PATH} is not valid TOML: {e}.') from None
    top = _Table(data, '', {'line-limit', 'team', 'reviewers', 'label', 'second-review'})
    second = _Table(
        top.any('second-review'),
        'second-review',
        {'paths', 'dependency-files', 'outside-authors'},
    )
    paths = second.any('paths', {})
    if not isinstance(paths, dict):
        raise SystemExit(f'{PATH}: [second-review.paths] must be a table.')
    rules: list[PathRule] = []
    for name, value in paths.items():
        rule = _Table(value, f'second-review.paths.{name}', {'reason', 'paths', 'except'})
        globs = rule.strings('paths')
        if not globs:
            raise SystemExit(f'{rule.where} has no paths.')
        rules.append(PathRule(name, rule.string('reason'), globs, rule.strings('except', ())))
    team = top.strings('team')
    reviewers = top.strings('reviewers', team)
    if not reviewers:
        raise SystemExit(f'{PATH} has no reviewers, so no approval would count.')
    return Config(
        team=frozenset(login.lower() for login in team),
        reviewers=frozenset(login.lower() for login in reviewers),
        line_limit=top.whole_number('line-limit'),
        path_rules=tuple(rules),
        dependency_files=second.strings('dependency-files', ()),
        outside_authors=second.boolean('outside-authors', True),
        label=top.string('label', 'full-review'),
    )
