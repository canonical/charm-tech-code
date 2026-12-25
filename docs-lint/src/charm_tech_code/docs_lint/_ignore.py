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


"""Dropping the alerts of raw-scope rules in places Vale skips for the others.

A rule that has to see markup, such as link text, runs on the raw source,
and Vale then checks code, ignored regions and `vale off` comments too. The
other rules never see those, and the failure note tells authors that code
format exempts a word, so the alerts of these rules found there are dropped.
"""

from __future__ import annotations

import os
import pathlib
import re
from collections.abc import Iterable

from ._report import Alert

# The rules that use `scope: raw`.
RAW_CHECKS = frozenset({'CharmTech.LinkText'})

# The directives whose content is code, as in `vale.ini`'s `BlockIgnores`.
CODE_DIRECTIVES = frozenset({'code-block', 'code', 'sourcecode', 'prompt', 'terminal', 'toctree'})

# A fence can open on a list item's own line. The text after a backtick fence
# can't have a backtick in it, or it is a code span at the start of a paragraph.
# A fence that's indented further, as in a nested list item, isn't recognised, and
# its code is read as text. The usual cost is a false alert, not a lost one.
_MD_FENCE = re.compile(r' {0,3}(?:(?:[-*+]|\d{1,9}[.)]) {1,4})?(`{3,}(?!.*`)|~{3,}|:{3,})(.*)$')
_MD_VALE_SWITCH = re.compile(r'\s*<!--\s*vale\s+(off|on)\s*-->\s*$')
_MD_VALE_RULE = re.compile(r'\s*<!--\s*vale\s+(CharmTech(?:\.LinkText)?)\s*=\s*(NO|YES)\s*-->\s*$')
_MD_CODE_SPAN = re.compile(r'(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)')

_RST_DIRECTIVE = re.compile(r'(\s*)\.\. ([\w-]+)::')
_RST_VALE_SWITCH = re.compile(r'\s*\.\. vale (off|on)\s*$')
_RST_VALE_RULE = re.compile(r'\s*\.\. vale (CharmTech(?:\.LinkText)?) = (NO|YES)\s*$')
_RST_INLINE = re.compile(r'``.+?``|:vale-ignore:`[^`]+`')


def _directive(info: str) -> str | None:
    match = re.match(r'\{([\w-]+)\}', info.strip())
    return match.group(1) if match else None


def _markdown(lines: list[str]) -> tuple[set[int], dict[int, list[tuple[int, int]]]]:
    blocked: set[int] = set()
    spans: dict[int, list[tuple[int, int]]] = {}
    fence: str | None = None
    opened = indent = 0
    code = False
    off = False
    misread: set[int] = set()
    number = 0
    while number < len(lines) or fence is not None:
        if number == len(lines):
            # A fence that never closes is more likely one this scan misread than
            # code, and an alert the author can see is better than a lost one. So
            # the scan goes back, and reads from the opening line on as text.
            misread.add(opened)
            blocked.difference_update(range(opened, len(lines) + 1))
            number = opened - 1
            fence = None
        line = lines[number]
        number += 1
        if fence is not None:
            if code:
                blocked.add(number)
            # A comment around the fence can end on the closing fence's line.
            closing = rf' {{0,{indent + 3}}}{re.escape(fence)}{re.escape(fence[0])}*\s*(?:-->\s*)?'
            if re.fullmatch(closing, line):
                fence = None
            continue
        if number not in misread and (match := _MD_FENCE.match(line)):
            marker, info = match.groups()
            if marker[0] != ':' and info.rstrip().endswith('-->'):
                # The end of a comment that opened on the fence's first line.
                continue
            directive = _directive(info)
            if marker[0] == ':' and directive not in CODE_DIRECTIVES:
                # A colon fence is an admonition unless it holds code, and what
                # is inside is read like any other text.
                continue
            fence = marker
            opened = number
            # In a list item, the closing fence is indented as far as the item's text.
            indent = match.start(1) if line[: match.start(1)].strip() else 0
            # A backtick or tilde fence is code unless it is a directive (such
            # as a note) that holds prose.
            code = directive is None or directive in CODE_DIRECTIVES
            if code:
                blocked.add(number)
            continue
        if match := _MD_VALE_SWITCH.match(line):
            off = match.group(1) == 'off'
        elif match := _MD_VALE_RULE.match(line):
            off = match.group(2) == 'NO'
        if off:
            blocked.add(number)
            continue
        spans[number] = [(m.start() + 1, m.end()) for m in _MD_CODE_SPAN.finditer(line)]
    return blocked, spans


def _rest(lines: list[str]) -> tuple[set[int], dict[int, list[tuple[int, int]]]]:
    blocked: set[int] = set()
    spans: dict[int, list[tuple[int, int]]] = {}
    literal_indent: int | None = None
    off = False
    for number, line in enumerate(lines, start=1):
        indent = len(line) - len(line.lstrip())
        if literal_indent is not None:
            if not line.strip() or indent > literal_indent:
                blocked.add(number)
                continue
            literal_indent = None
        if match := _RST_VALE_SWITCH.match(line):
            off = match.group(1) == 'off'
        elif match := _RST_VALE_RULE.match(line):
            off = match.group(2) == 'NO'
        if off:
            blocked.add(number)
            continue
        if match := _RST_DIRECTIVE.match(line):
            if match.group(2) in CODE_DIRECTIVES:
                literal_indent = indent
                blocked.add(number)
                continue
        elif line.rstrip().endswith('::'):
            # A paragraph ending in `::` introduces a literal block.
            literal_indent = indent
        spans[number] = [(m.start() + 1, m.end()) for m in _RST_INLINE.finditer(line)]
    return blocked, spans


def drop_shielded(
    alerts: Iterable[Alert], *, cwd: str | os.PathLike[str] | None = None
) -> list[Alert]:
    """Return the alerts, less those of raw-scope rules in code or ignored text.

    Code is a fenced or literal block, or an inline code span (in reST, an
    inline literal or the `vale-ignore` role). Ignored text is between
    `vale off` and `vale on` comments, or where a comment turns the rule
    or the whole style off.
    """
    alerts = list(alerts)
    cache: dict[str, tuple[set[int], dict[int, list[tuple[int, int]]]]] = {}
    kept: list[Alert] = []
    for alert in alerts:
        if alert.check not in RAW_CHECKS:
            kept.append(alert)
            continue
        if alert.path not in cache:
            path = pathlib.Path(cwd or '.') / alert.path
            lines = path.read_text(encoding='utf-8', errors='replace').split('\n')
            scan = _rest if path.suffix == '.rst' else _markdown
            cache[alert.path] = scan(lines)
        blocked, spans = cache[alert.path]
        if alert.line in blocked:
            continue
        if any(start <= alert.column <= end for start, end in spans.get(alert.line, ())):
            continue
        kept.append(alert)
    return kept
