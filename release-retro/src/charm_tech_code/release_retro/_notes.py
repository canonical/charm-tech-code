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
"""The title and notes as drafted, against the title and notes as merged.

The propose-release workflow writes both into the pull request description,
between hidden markers, and people edit them there. The first version of the
description is what the model wrote, and the last is what was published, so
comparing the two shows what people changed.
"""

from __future__ import annotations

import dataclasses
import difflib
import re

_MARKERS = {
    'title': ('<!-- release-title:start -->', '<!-- release-title:end -->'),
    'notes': ('<!-- release-notes:start -->', '<!-- release-notes:end -->'),
}

# How alike two paragraphs have to be to count as one paragraph edited, rather
# than one cut and another written in its place.
_SAME_PARAGRAPH = 0.5


def between_markers(body: str, which: str) -> str | None:
    """Return the text between a pair of markers, or None if they are missing."""
    start, end = _MARKERS[which]
    match = re.search(re.escape(start) + r'(.*?)' + re.escape(end), body, re.DOTALL)
    if match is None:
        return None
    return match.group(1).strip()


def paragraphs(text: str) -> list[str]:
    """Split Markdown into blocks at blank lines, keeping a fenced block whole."""
    blocks: list[str] = []
    current: list[str] = []
    fenced = False
    for line in text.splitlines():
        if line.startswith('```'):
            fenced = not fenced
        if not line.strip() and not fenced:
            if current:
                blocks.append('\n'.join(current))
                current = []
            continue
        current.append(line)
    if current:
        blocks.append('\n'.join(current))
    return blocks


@dataclasses.dataclass(frozen=True)
class Change:
    """One paragraph-level difference between the draft and the final notes.

    `kind` is `edited`, `cut` or `added`. A cut paragraph has no `final`,
    and an added one has no `draft`.
    """

    kind: str
    draft: str | None
    final: str | None


def compare(draft: str, final: str) -> list[Change]:
    """Return the paragraphs that differ: edits and cuts in draft order, then additions.

    Paragraphs that are unchanged and in the same order are left out. The rest
    are paired up across the whole text rather than within each changed run,
    so that a paragraph that was moved and edited still shows as one edit.
    """
    old = paragraphs(draft)
    new = paragraphs(final)
    old_changed: list[str] = []
    new_changed: list[str] = []
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != 'equal':
            old_changed.extend(old[i1:i2])
            new_changed.extend(new[j1:j2])
    return _pair(old_changed, new_changed)


def _pair(old: list[str], new: list[str]) -> list[Change]:
    """Match the paragraphs of a changed run up as edits, cuts and additions.

    Each draft paragraph is paired with the most similar final paragraph not
    yet taken, if they are alike enough, so that a reworded paragraph shows as
    one edit rather than as a cut and an addition.
    """
    changes: list[Change] = []
    taken: set[int] = set()
    for paragraph in old:
        best, best_ratio = None, _SAME_PARAGRAPH
        for index, candidate in enumerate(new):
            if index in taken:
                continue
            ratio = similarity(paragraph, candidate)
            if ratio >= best_ratio:
                best, best_ratio = index, ratio
        if best is None:
            changes.append(Change('cut', paragraph, None))
        else:
            taken.add(best)
            changes.append(Change('edited', paragraph, new[best]))
    changes.extend(
        Change('added', None, paragraph)
        for index, paragraph in enumerate(new)
        if index not in taken
    )
    return changes


def similarity(first: str, second: str) -> float:
    """Say how alike two paragraphs are, from 0 to 1.

    A paragraph that was only trimmed, or only added to, counts as the same
    paragraph however much was cut, since that is still one edit.
    """
    shorter, longer = sorted((first.strip(), second.strip()), key=len)
    if shorter and shorter.rstrip('.') in longer:
        return 1.0
    return difflib.SequenceMatcher(a=first, b=second, autojunk=False).ratio()


def word_count(text: str) -> int:
    """Count the words in some Markdown, roughly."""
    return len(text.split())
