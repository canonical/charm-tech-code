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


from __future__ import annotations

import textwrap

import pytest

from charm_tech_code.docs_lint._diff import added_lines


def _diff(text: str) -> str:
    return textwrap.dedent(text).lstrip('\n')


def test_modified_file_with_two_hunks():
    diff = _diff("""
        diff --git a/docs/index.md b/docs/index.md
        index 1111111..2222222 100644
        --- a/docs/index.md
        +++ b/docs/index.md
        @@ -3 +3 @@ Intro
        -Old line.
        +New line.
        @@ -10,0 +11,2 @@ More
        +Added one.
        +Added two.
    """)
    assert added_lines(diff) == {'docs/index.md': {3, 11, 12}}


def test_new_file():
    diff = _diff("""
        diff --git a/docs/new.md b/docs/new.md
        new file mode 100644
        index 0000000..3333333
        --- /dev/null
        +++ b/docs/new.md
        @@ -0,0 +1,3 @@
        +# Title
        +
        +Text.
    """)
    assert added_lines(diff) == {'docs/new.md': {1, 2, 3}}


def test_deleted_lines_only_and_deleted_file_add_nothing():
    diff = _diff("""
        diff --git a/docs/a.md b/docs/a.md
        index 1111111..2222222 100644
        --- a/docs/a.md
        +++ b/docs/a.md
        @@ -4,2 +3,0 @@
        -Gone.
        -Also gone.
        diff --git a/docs/b.md b/docs/b.md
        deleted file mode 100644
        index 4444444..0000000
        --- a/docs/b.md
        +++ /dev/null
        @@ -1 +0,0 @@
        -Bye.
    """)
    assert added_lines(diff) == {}


def test_rename_without_changes_adds_nothing_and_with_changes_uses_new_path():
    diff = _diff("""
        diff --git a/docs/old.md b/docs/moved.md
        similarity index 100%
        rename from docs/old.md
        rename to docs/moved.md
        diff --git a/docs/x.md b/docs/y.md
        similarity index 90%
        rename from docs/x.md
        rename to docs/y.md
        index 1111111..2222222 100644
        --- a/docs/x.md
        +++ b/docs/y.md
        @@ -2 +2 @@
        -Before.
        +After.
    """)
    assert added_lines(diff) == {'docs/y.md': {2}}


def test_content_that_looks_like_a_header_is_content():
    diff = _diff("""
        diff --git a/docs/a.md b/docs/a.md
        index 1111111..2222222 100644
        --- a/docs/a.md
        +++ b/docs/a.md
        @@ -1,0 +2,3 @@
        +++ not a header
        +diff --git not a header either
        +@@ -1 +1 @@ nor this
    """)
    assert added_lines(diff) == {'docs/a.md': {2, 3, 4}}


def test_no_newline_marker_is_ignored():
    diff = _diff("""
        diff --git a/a.rst b/a.rst
        index 1111111..2222222 100644
        --- a/a.rst
        +++ b/a.rst
        @@ -5 +5,2 @@
        -Last
        \\ No newline at end of file
        +Last
        +More
        \\ No newline at end of file
    """)
    assert added_lines(diff) == {'a.rst': {5, 6}}


def test_context_lines_are_counted_but_not_added():
    diff = _diff("""
        diff --git a/a.md b/a.md
        index 1111111..2222222 100644
        --- a/a.md
        +++ b/a.md
        @@ -1,4 +1,5 @@
         One.
        -Two.
        +Two, changed.
        +Two and a half.
         Three.
         Four.
    """)
    assert added_lines(diff) == {'a.md': {2, 3}}


def test_quoted_path_with_non_ascii_and_a_space():
    diff = _diff("""
        diff --git "a/docs/caf\\303\\251 notes.md" "b/docs/caf\\303\\251 notes.md"
        index 1111111..2222222 100644
        --- "a/docs/caf\\303\\251 notes.md"
        +++ "b/docs/caf\\303\\251 notes.md"
        @@ -0,0 +1 @@
        +Text.
    """)
    assert added_lines(diff) == {'docs/café notes.md': {1}}


def test_empty_diff():
    assert added_lines('') == {}


@pytest.mark.parametrize('separator', ['\u2028', '\x85', '\x0c'])
def test_only_a_newline_ends_a_line(separator: str):
    # Python's str.splitlines() also breaks on these, which would make the
    # text after one look like a line of its own (here, a context line).
    diff = (
        'diff --git a/a.md b/a.md\n'
        '--- a/a.md\n'
        '+++ b/a.md\n'
        '@@ -4,0 +5,4 @@\n'
        '+One.\n'
        f'+Two{separator} and a half.\n'
        '+Three.\n'
        '+Four.\n'
    )
    assert added_lines(diff) == {'a.md': {5, 6, 7, 8}}


def test_crlf_lines():
    diff = (
        'diff --git a/a.md b/a.md\r\n'
        '--- a/a.md\r\n'
        '+++ b/a.md\r\n'
        '@@ -1 +1,2 @@\r\n'
        '-Old.\r\n'
        '+New.\r\n'
        '+Newer.\r\n'
    )
    assert added_lines(diff) == {'a.md': {1, 2}}
