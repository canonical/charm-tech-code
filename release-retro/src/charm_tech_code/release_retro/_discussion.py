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
"""What people said on the release pull request."""

from __future__ import annotations

import dataclasses
import re

# The line that opens a suggested edit. The fence can be longer than three
# backticks, if the suggestion has a fenced block in it.
_SUGGESTION = re.compile(r'\s*(`{3,})suggestion\b')

# Bots that post from ordinary user accounts, so GitHub doesn't mark them as bots.
_BOT_USERS = frozenset({'chapman-von-monty', 'prints-charming-bot'})


@dataclasses.dataclass(frozen=True)
class Remark:
    """A comment, a review, or an inline review comment, by a person."""

    author: str
    url: str
    body: str
    path: str | None = None


def is_suggestion_only(body: str) -> bool:
    """Say whether a comment is one or more suggested edits and nothing else.

    The edits show up in the changelog or the notes comparison, so these
    comments are counted rather than repeated.
    """
    fence = None
    found = False
    for line in body.splitlines():
        if fence is not None:
            # Only backticks, and at least as many, close a fence.
            if line.strip().startswith(fence) and not line.strip(' \t`'):
                fence = None
        elif opening := _SUGGESTION.match(line):
            fence = opening.group(1)
            found = True
        elif line.strip():
            return False
    return found


def is_bot(user: dict) -> bool:
    """Say whether a GitHub user is an app or a bot account."""
    login = user.get('login', '')
    return user.get('type') == 'Bot' or login.endswith('[bot]') or login in _BOT_USERS


def remarks(
    comments: list[dict], reviews: list[dict], inline: list[dict]
) -> tuple[list[Remark], int]:
    """Return what people wrote, oldest first, and how many bare suggestions there were."""
    found = [
        (comment['created_at'], _remark(comment))
        for comment in comments
        if not is_bot(comment['user'])
    ]
    found.extend(
        (review['submitted_at'], _remark(review))
        for review in reviews
        if review.get('body', '').strip() and not is_bot(review['user'])
    )
    suggestions = 0
    for comment in inline:
        if is_bot(comment['user']):
            continue
        if is_suggestion_only(comment['body']):
            suggestions += 1
            continue
        found.append((comment['created_at'], _remark(comment, path=comment.get('path'))))
    found.sort(key=lambda pair: pair[0])
    return [remark for _, remark in found], suggestions


def _remark(item: dict, path: str | None = None) -> Remark:
    return Remark(
        author=item['user']['login'],
        url=item['html_url'],
        body=item['body'].replace('\r\n', '\n').strip(),
        path=path,
    )


def bot_reports(comments: list[dict]) -> list[tuple[str, str, str]]:
    """Return the login, heading and link of each report a bot posted, such as Hyrum's."""
    found: list[tuple[str, str, str]] = []
    for comment in comments:
        if not is_bot(comment['user']):
            continue
        first = comment['body'].strip().splitlines()[0] if comment['body'].strip() else ''
        found.append((comment['user']['login'], first.lstrip('# ').strip(), comment['html_url']))
    return found
