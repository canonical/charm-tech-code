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


"""Loading and checking the routing table.

The table is TOML so that a change to who reviews what is a small, reviewed
pull request rather than a code change. Everything that can be wrong with it
is caught here, when it is loaded, rather than halfway through routing a pull
request: an unknown key, a misspelt `pick`, a repository named by a rule but
missing from `repos`, or a repository with no rule of its own to fall back to.
"""

from __future__ import annotations

import dataclasses
import functools
import importlib.resources
import pathlib
import re
import sys
from collections.abc import Mapping
from typing import Any

from ._constants import ROUTING_FILE

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised by the 3.10 CI job
    import tomli as tomllib

# The rule takes the first candidate at or under the threshold, or the least
# loaded if everyone is over it.
FIRST_UNDER_THRESHOLD = 'first-under-threshold'
# The rule always takes the least loaded candidate.
LEAST_LOADED = 'least-loaded'
PICKS = (FIRST_UNDER_THRESHOLD, LEAST_LOADED)

# `then = "repo"`: when nobody in this rule is at or under the threshold, use
# the rule the pull request's repository would otherwise get.
THEN_REPO = 'repo'

ALL_REPOS = '*'

_TOP_LEVEL_KEYS = frozenset({'threshold', 'repos', 'excluded', 'rule'})
_RULE_KEYS = frozenset({'repo', 'paths', 'reviewers', 'then', 'pick'})


class ConfigError(ValueError):
    """The routing table can't be used, and why."""


@functools.cache
def _compile_glob(pattern: str) -> re.Pattern[str]:
    """Turn a path glob into a regular expression matching a whole path.

    `*` and `?` stop at a `/`; `**` crosses them, and `**/` also matches no
    directory at all, so `**/*.md` matches a `README.md` at the root as well
    as `docs/index.md`. `fnmatch` can't be used as it stands: its `*` matches
    `/`, and `**/*.md` would then miss the root.
    """
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith('**/', i):
            out.append('(?:.*/)?')
            i += 3
        elif pattern.startswith('**', i):
            out.append('.*')
            i += 2
        elif pattern[i] == '*':
            out.append('[^/]*')
            i += 1
        elif pattern[i] == '?':
            out.append('[^/]')
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile(''.join(out) + r'\Z')


def glob_match(pattern: str, path: str) -> bool:
    """Whether `path` (relative to the repository root) matches `pattern`."""
    return _compile_glob(pattern).match(path) is not None


@dataclasses.dataclass(frozen=True)
class Rule:
    """One `[[rule]]` of the routing table."""

    number: int
    """Its position in the file, counting from 1, for messages."""
    repos: tuple[str, ...]
    paths: tuple[str, ...]
    reviewers: tuple[str, ...]
    then: str | None = None
    pick: str = FIRST_UNDER_THRESHOLD

    @property
    def any_repo(self) -> bool:
        """Whether the rule applies in every repository."""
        return self.repos == (ALL_REPOS,)

    def applies_to(self, repo: str) -> bool:
        """Whether the rule applies to pull requests in `repo`."""
        return self.any_repo or repo in self.repos

    def matches(self, path: str) -> bool:
        """Whether any of the rule's path globs matches `path`."""
        return any(glob_match(pattern, path) for pattern in self.paths)

    def label(self, repo: str) -> str:
        """A short description as seen from `repo`: `hyrum`, or `docs/**, **/*.md in any repo`."""
        where = 'any repo' if self.any_repo else repo
        if self.paths == ('**',):
            return where
        return f'{", ".join(self.paths)} in {where}'


@dataclasses.dataclass(frozen=True)
class Config:
    """The whole routing table."""

    threshold: int
    repos: tuple[str, ...]
    excluded: Mapping[str, str]
    rules: tuple[Rule, ...]

    def rules_for(self, repo: str) -> tuple[Rule, ...]:
        """The rules that apply in `repo`, in file order."""
        return tuple(rule for rule in self.rules if rule.applies_to(repo))

    def default_rule(self, repo: str) -> Rule:
        """The first rule that names `repo` itself, rather than every repository.

        A file that no rule's paths match goes here, and so does a rule's
        `then = "repo"`. Loading checks that every repository has one.
        """
        return next(r for r in self.rules if not r.any_repo and repo in r.repos)


def _strings(value: Any, where: str, *, allow_empty: bool = False) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f'{where} must be a list of non-empty strings')
    if not value and not allow_empty:
        raise ConfigError(f'{where} must not be empty')
    if len(set(value)) != len(value):
        raise ConfigError(f'{where} lists the same name twice')
    return tuple(value)


def _parse_rule(
    number: int, raw: Any, repos: tuple[str, ...], excluded: Mapping[str, str]
) -> Rule:
    where = f'rule {number}'
    if not isinstance(raw, dict):
        raise ConfigError(f'{where} must be a table')
    unknown = set(raw) - _RULE_KEYS
    if unknown:
        raise ConfigError(f'{where} has unknown keys: {", ".join(sorted(unknown))}')
    for key in ('repo', 'paths', 'reviewers'):
        if key not in raw:
            raise ConfigError(f'{where} has no `{key}`')
    repo = raw['repo']
    rule_repos = (repo,) if isinstance(repo, str) else _strings(repo, f'{where} `repo`')
    if ALL_REPOS in rule_repos and len(rule_repos) > 1:
        raise ConfigError(f'{where} `repo` mixes "*" with named repos')
    for name in rule_repos:
        if name == ALL_REPOS:
            continue
        if name in excluded:
            raise ConfigError(f'{where} names {name}, which is excluded: {excluded[name]}')
        if name not in repos:
            raise ConfigError(f'{where} names {name}, which is not in `repos`')
    then = raw.get('then')
    if then is not None and then != THEN_REPO:
        raise ConfigError(f'{where} `then` must be "{THEN_REPO}" if given, not {then!r}')
    pick = raw.get('pick', FIRST_UNDER_THRESHOLD)
    if pick not in PICKS:
        raise ConfigError(f'{where} `pick` must be one of {", ".join(PICKS)}, not {pick!r}')
    if then is not None and pick == LEAST_LOADED:
        # Least-loaded never consults the threshold, so it would never fall through.
        raise ConfigError(
            f'{where} has `then` and `pick = "{LEAST_LOADED}"`, which never falls through'
        )
    return Rule(
        number=number,
        repos=rule_repos,
        paths=_strings(raw['paths'], f'{where} `paths`'),
        reviewers=_strings(raw['reviewers'], f'{where} `reviewers`'),
        then=then,
        pick=pick,
    )


def parse_config(text: str) -> Config:
    """Parse and check a routing table given as TOML text."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f'not valid TOML: {e}') from None
    unknown = set(raw) - _TOP_LEVEL_KEYS
    if unknown:
        raise ConfigError(f'unknown keys: {", ".join(sorted(unknown))}')
    threshold = raw.get('threshold')
    if not isinstance(threshold, int) or isinstance(threshold, bool) or threshold < 0:
        raise ConfigError('`threshold` must be a whole number, 0 or more')
    repos = _strings(raw.get('repos'), '`repos`')
    excluded = raw.get('excluded', {})
    if not isinstance(excluded, dict) or not all(
        isinstance(v, str) and v for v in excluded.values()
    ):
        raise ConfigError('`excluded` must map each repo to the reason it is excluded')
    both = sorted(set(excluded) & set(repos))
    if both:
        raise ConfigError(f'{", ".join(both)} is both in `repos` and excluded')
    raw_rules = raw.get('rule')
    if not isinstance(raw_rules, list) or not raw_rules:
        raise ConfigError('there must be at least one [[rule]]')
    rules = tuple(
        _parse_rule(number, r, repos, excluded) for number, r in enumerate(raw_rules, start=1)
    )
    config = Config(threshold=threshold, repos=repos, excluded=dict(excluded), rules=rules)
    without = [repo for repo in repos if not any(repo in r.repos for r in rules)]
    if without:
        raise ConfigError(
            f'no rule names {", ".join(without)}, so there is nothing to fall back to there'
        )
    return config


def load_config(path: pathlib.Path | None = None) -> Config:
    """Load the routing table from `path`, or the one shipped with the package."""
    if path is None:
        text = (
            importlib.resources
            .files('charm_tech_code.review_route')
            .joinpath(ROUTING_FILE)
            .read_text()
        )
    else:
        text = path.read_text()
    return parse_config(text)
