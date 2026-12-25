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

# The number in a link to an entry's pull request, `[#123](https://.../pull/123)`.
# It's there twice, and someone correcting it can miss one of them.
_PULL_NUMBER = re.compile(r'(?:\[#|/pull/)(\d+)')


@dataclasses.dataclass(frozen=True)
class LineEdit:
    """One changelog line that was edited, cut or added.

    `kind` says what changed, as far as it can be told from the line alone:
    `backticks` when only backticks were added or removed, `type prefix`
    when a leading `Feat: ` (or similar) was removed, added or changed, `type
    prefix and backticks` for both, `reworded` for any other edit, and `cut`
    or `added` for a line with no partner. A line that is somewhere else now
    is `moved`, or `moved and ` one of those if it was edited as well.
    """

    kind: str
    before: str | None
    after: str | None


# Compared by identity, because a duplicated entry is two lines with the same text.
@dataclasses.dataclass(frozen=True, eq=False)
class _Line:
    """A removed or added line, and which run of changed lines it was in."""

    block: int
    text: str

    @property
    def pulls(self) -> set[str]:
        return set(_PULL_NUMBER.findall(self.text))


def from_patch(patch: str) -> list[LineEdit]:
    """Return the edits in a unified diff of the changelog.

    Only the `*` lines are looked at: headings and blank lines moving around
    are a side effect of the lines under them changing.
    """
    removed: list[_Line] = []
    added: list[_Line] = []
    block = 0
    for line in patch.splitlines():
        if line.startswith('-* '):
            removed.append(_Line(block, line[1:]))
        elif line.startswith('+* '):
            added.append(_Line(block, line[1:]))
        elif not line.startswith(('-', '+')):
            block += 1

    partners: dict[_Line, _Line] = {}
    remaining = list(added)
    # By pull request first, so that a likeness can't take a line that belongs
    # to another entry.
    for find in (_same_pull, _closest):
        for before in removed:
            if before in partners:
                continue
            partner = find(before, remaining)
            if partner is not None:
                partners[before] = partner
                remaining.remove(partner)

    edits: list[tuple[int, LineEdit]] = []
    for before in removed:
        after = partners.get(before)
        if after is None:
            edits.append((before.block, LineEdit('cut', before.text, None)))
        else:
            edits.append((before.block, LineEdit(_kind(before, after), before.text, after.text)))
    edits.extend((after.block, LineEdit('added', None, after.text)) for after in remaining)
    return [edit for _, edit in sorted(edits, key=lambda pair: pair[0])]


def _kind(before: _Line, after: _Line) -> str:
    if before.block == after.block:
        return classify(before.text, after.text)
    if before.text == after.text:
        return 'moved'
    return f'moved and {classify(before.text, after.text)}'


def _same_pull(line: _Line, candidates: list[_Line]) -> _Line | None:
    """Return the candidate that links to the same pull request, wherever it is."""
    return next((c for c in candidates if c.pulls & line.pulls), None)


def _closest(line: _Line, candidates: list[_Line]) -> _Line | None:
    """Return the candidate in the same place that is most like the line, if any is enough.

    Lines that link to different pull requests are different entries, however
    alike they are. Much of each line is the link, so they often are.
    """
    normalised = _normalise(line.text)
    best, best_ratio = None, 0.6
    for candidate in candidates:
        if candidate.block != line.block or (candidate.pulls and line.pulls):
            continue
        ratio = difflib.SequenceMatcher(
            a=normalised, b=_normalise(candidate.text), autojunk=False
        ).ratio()
        if ratio >= best_ratio:
            best, best_ratio = candidate, ratio
    return best


def _normalise(line: str) -> str:
    return _TYPE_PREFIX.sub(r'\1', line).replace('`', '')


def _type_prefix(line: str) -> str:
    match = _TYPE_PREFIX.match(line)
    return match.group() if match else ''


def classify(before: str, after: str) -> str:
    """Say what kind of edit turned one changelog line into another."""
    if _normalise(before) != _normalise(after):
        return 'reworded'
    kinds: list[str] = []
    if _type_prefix(before) != _type_prefix(after):
        kinds.append('type prefix')
    # The lines are the same apart from the prefix and backticks, so whatever
    # is left once the prefix is gone is a change of backticks.
    if _TYPE_PREFIX.sub(r'\1', before) != _TYPE_PREFIX.sub(r'\1', after):
        kinds.append('backticks')
    return ' and '.join(kinds) or 'reworded'
