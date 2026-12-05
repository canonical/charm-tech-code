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


"""Suggestions for a pull request title, before it becomes a changelog line.

A squash-merged pull request's title is the commit subject, and the commit
subject is the changelog bullet. Fixing a title when the pull request is
open costs its author one edit; fixing it in the release pull request costs
the reviewer one suggestion per line, all at once.

These are suggestions, not rules. Each check is a heuristic, and a title
that deliberately breaks one (a name that really is lower case) is fine as
it stands. A caller should show them, not fail on them.
"""

from __future__ import annotations

from ._constants import CODE_SPAN_REGEX, COMMIT_SUBJECT_REGEX, PR_SUFFIX_REGEX
from ._parse import code_spans, word_regex

# Abbreviations to rephrase without, which the changelog can't spell out by
# swapping in a replacement. The ones it can are in `SPELLED_OUT`, and are
# left in the title, where room is short.
REPHRASE: tuple[str, ...] = ('i.e.',)

# Product names, as they are written in prose. A lower-case one outside
# backticks is most likely the product rather than the package or the
# command, which would belong in backticks.
PRODUCT_NAMES: tuple[str, ...] = (
    'Charmcraft',
    'Charmhub',
    'Concierge',
    'Jubilant',
    'Juju',
    'Kubernetes',
    'Multipass',
    'Ops',
    'Pebble',
    'Rockcraft',
    'Snapcraft',
)

# The product names that are also a command or a package, so that the lower
# case might be deliberate.
COMMANDS: frozenset[str] = frozenset(PRODUCT_NAMES) - {'Charmhub', 'Kubernetes'}


def _words(text: str, word: str) -> bool:
    """Whether `word` is in `text` as a word of its own; see `word_regex`."""
    return word_regex(word).search(text) is not None


def title_suggestions(title: str) -> list[str]:
    """Return suggestions for improving a pull request title, one sentence each.

    Only the summary after the conventional-commit type is looked at.
    Whether the type is valid is a different check, so a title that is not
    a conventional-commit one gets no suggestions here rather than an error.
    """
    title = title.strip()
    if suffix := PR_SUFFIX_REGEX.search(title):
        title = title[: suffix.start()]
    match = COMMIT_SUBJECT_REGEX.match(title)
    if not match:
        return []
    summary = match.group('summary').strip()

    suggestions: list[str] = []

    # Code isn't suggested for backticks, because the changelog line puts it
    # in them (see `_parse.code_spans`). Words that are code are still not
    # checked as prose, whether or not the title already has them in backticks.
    prose = CODE_SPAN_REGEX.sub(' ', code_spans(summary))

    suggestions.extend(
        f'Rephrase to avoid "{short}".' for short in REPHRASE if _words(prose, short)
    )

    for name in PRODUCT_NAMES:
        lower = name.lower()
        # The changelog line capitalises the summary's first letter (see
        # `_parse._capitalise`), so a name that starts the summary is fine.
        checked = prose
        if _words(prose[: len(lower) + 1], lower):
            checked = prose[len(lower) :]
        if not _words(checked, lower):
            continue
        if name in COMMANDS:
            suggestions.append(
                f'Write "{name}" with a capital, if it means the product. If it means '
                f'the package or the command, put `{lower}` in backticks.'
            )
        else:
            suggestions.append(f'Write "{name}" with a capital.')

    return suggestions
