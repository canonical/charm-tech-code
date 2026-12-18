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
"""The changelog lines people edited before the release was merged.

The first commit on a release branch is the workflow's, so the difference
between it and the branch's last commit is everything people changed by hand.
"""

from __future__ import annotations

import dataclasses
import difflib
import re

# What a changelog line looks like with its conventional-commit type kept as
# a prefix, as a breaking change has it: `* Feat: add the thing`.
_TYPE_PREFIX = re.compile(r'^(\* )[A-Z][a-z]+: ')


@dataclasses.dataclass(frozen=True)
class LineEdit:
    """One changelog line that was edited, cut or added.

    `kind` says what changed, as far as it can be told from the line alone:
    `backticks` when only backticks were added or removed, `type prefix`
    when a leading `Feat: ` (or similar) was removed, `type prefix and
    backticks` for both, `reworded` for any other edit, and `cut` or
    `added` for a line with no partner.
    """

    kind: str
    before: str | None
    after: str | None


def from_patch(patch: str) -> list[LineEdit]:
    """Return the edits in a unified diff of the changelog.

    Only the `*` lines are looked at: headings and blank lines moving around
    are a side effect of the lines under them changing.
    """
    edits: list[LineEdit] = []
    removed: list[str] = []
    added: list[str] = []
    for line in [*patch.splitlines(), '']:
        if line.startswith('-* '):
            removed.append(line[1:])
        elif line.startswith('+* '):
            added.append(line[1:])
        elif not line.startswith(('-', '+')):
            edits.extend(_pair(removed, added))
            removed, added = [], []
    return edits


def _pair(removed: list[str], added: list[str]) -> list[LineEdit]:
    """Pair the removed and added lines of one hunk up as edits."""
    edits: list[LineEdit] = []
    remaining = list(added)
    for before in removed:
        partner = _closest(before, remaining)
        if partner is None:
            edits.append(LineEdit('cut', before, None))
            continue
        remaining.remove(partner)
        edits.append(LineEdit(classify(before, partner), before, partner))
    edits.extend(LineEdit('added', None, after) for after in remaining)
    return edits


def _closest(line: str, candidates: list[str]) -> str | None:
    """Return the candidate most like the line, if any is alike enough."""
    normalised = _normalise(line)
    best, best_ratio = None, 0.6
    for candidate in candidates:
        ratio = difflib.SequenceMatcher(
            a=normalised, b=_normalise(candidate), autojunk=False
        ).ratio()
        if ratio >= best_ratio:
            best, best_ratio = candidate, ratio
    return best


def _normalise(line: str) -> str:
    return _TYPE_PREFIX.sub(r'\1', line).replace('`', '')


def classify(before: str, after: str) -> str:
    """Say what kind of edit turned one changelog line into another."""
    if _normalise(before) != _normalise(after):
        return 'reworded'
    kinds: list[str] = []
    if _TYPE_PREFIX.match(before) and not _TYPE_PREFIX.match(after):
        kinds.append('type prefix')
    # The lines are the same apart from the prefix and backticks, so whatever
    # is left once the prefix is gone is a change of backticks.
    if _TYPE_PREFIX.sub(r'\1', before) != after:
        kinds.append('backticks')
    return ' and '.join(kinds) or 'reworded'
