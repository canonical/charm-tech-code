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


"""Which lines a unified diff adds, by file."""

from __future__ import annotations

import re

_HUNK = re.compile(r'^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')

# Git writes a path in double quotes, with C-style escapes, when it holds a
# character that would otherwise be ambiguous (a non-ASCII byte, a tab, a
# quote or a backslash).
_ESCAPES = {'a': 7, 'b': 8, 't': 9, 'n': 10, 'v': 11, 'f': 12, 'r': 13, '"': 34, '\\': 92}


def _unquote(path: str) -> str:
    if not (path.startswith('"') and path.endswith('"')):
        return path
    body = path[1:-1]
    out = bytearray()
    i = 0
    while i < len(body):
        ch = body[i]
        if ch != '\\':
            out.extend(ch.encode())
            i += 1
            continue
        nxt = body[i + 1]
        if nxt in _ESCAPES:
            out.append(_ESCAPES[nxt])
            i += 2
        else:
            out.append(int(body[i + 1 : i + 4], 8))
            i += 4
    return out.decode('utf-8', errors='surrogateescape')


def _new_path(header: str) -> str | None:
    """Return the path from a `+++` line, or None for a deleted file."""
    path = _unquote(header[4:].rstrip('\n').split('\t', 1)[0])
    if path == '/dev/null':
        return None
    return path[2:] if path.startswith('b/') else path


def added_lines(diff: str) -> dict[str, set[int]]:
    """Return the line numbers, in the new version, that `diff` adds to each file.

    `diff` is `git diff` output with any amount of context (the console
    script uses `-U0`), and with git's default `a/` and `b/` prefixes. A file
    whose diff adds nothing (a pure deletion of lines, a rename, a mode
    change, a deleted file) is left out.

    The hunk header's counts say how many lines the hunk holds, so a line of
    content that happens to start with `+++` or `diff --git` is never taken
    for a header.
    """
    result: dict[str, set[int]] = {}
    path: str | None = None
    old_left = new_left = 0
    line_no = 0
    # Only a newline ends a line, as in git and Vale: str.splitlines() also
    # breaks on characters such as U+2028 that can appear inside a line.
    for raw in diff.split('\n'):
        line = raw.removesuffix('\r')
        if old_left > 0 or new_left > 0:
            tag = line[:1]
            # Vale, unlike git, also ends a line at a lone carriage return,
            # so a line with some is several lines in Vale's numbering.
            span = 1 + line.count('\r')
            if tag == '+':
                if path is not None:
                    result.setdefault(path, set()).update(range(line_no, line_no + span))
                line_no += span
                new_left -= 1
            elif tag == '-':
                old_left -= 1
            elif tag == ' ':
                line_no += span
                old_left -= 1
                new_left -= 1
            # A `\ No newline at end of file` marker counts for neither side.
            continue
        if line.startswith('diff --git '):
            path = None
        elif line.startswith('+++ '):
            path = _new_path(line)
        elif match := _HUNK.match(line):
            old_count, start, new_count = match.groups()
            old_left = int(old_count) if old_count is not None else 1
            new_left = int(new_count) if new_count is not None else 1
            line_no = int(start)
    return result
