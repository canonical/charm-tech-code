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

from charm_tech_code.docs_lint._report import (
    ON_PURPOSE,
    Alert,
    exit_status,
    format_alert,
    format_annotation,
    keep_added,
    summary,
)


def _alert(path='a.md', line=1, check='CharmTech.Latin', severity='error', column=1):
    return Alert(path, line, column, check, f'{check} message', severity)


def test_keep_added_keeps_only_alerts_on_added_lines():
    alerts = [
        _alert(line=3),
        _alert(line=4),
        _alert(path='b.md', line=3),
        _alert(path='c.md', line=1),
    ]
    kept = keep_added(alerts, {'a.md': {3}, 'b.md': {1, 2}})
    assert kept == [_alert(line=3)]


def test_keep_added_sorts_by_path_line_and_column():
    alerts = [_alert(path='b.md'), _alert(line=2, column=5), _alert(line=2, column=1)]
    kept = keep_added(alerts, {'a.md': {2}, 'b.md': {1}})
    assert kept == [_alert(line=2, column=1), _alert(line=2, column=5), _alert(path='b.md')]


def test_format_alert():
    alert = Alert(
        'docs/a.md', 12, 4, 'CharmTech.Latin', "Use 'and so on' instead of 'etc.'.", 'error'
    )
    assert format_alert(alert) == (
        "docs/a.md:12: [CharmTech.Latin] Use 'and so on' instead of 'etc.'."
    )


def test_exit_status_fails_only_on_an_error_level_alert():
    assert exit_status([], warnings_only=False) == 0
    assert exit_status([_alert(severity='warning')], warnings_only=False) == 0
    assert exit_status([_alert(severity='suggestion')], warnings_only=False) == 0
    assert exit_status([_alert(severity='warning'), _alert()], warnings_only=False) == 1


def test_exit_status_never_fails_in_warnings_only_mode():
    assert exit_status([_alert()], warnings_only=True) == 0


def test_summary_explains_writing_about_a_word_only_when_failing():
    failing = summary([_alert(), _alert(severity='warning')], files=2, warnings_only=False)
    assert failing.startswith('docs-lint: 1 error and 1 warning in 2 files.')
    assert ON_PURPOSE in failing
    assert '{vale-ignore}`via`' in failing
    assert ':vale-ignore:`via`' in failing

    warned = summary([_alert()], files=1, warnings_only=True)
    assert 'do not fail' in warned
    assert ON_PURPOSE not in warned

    assert ON_PURPOSE not in summary([_alert(severity='warning')], files=1, warnings_only=False)
    assert summary([], files=3, warnings_only=False) == 'docs-lint: no alerts in 3 files.'


def test_annotation_kind_follows_the_mode():
    assert format_annotation(_alert(), warnings_only=False).startswith('::error ')
    assert format_annotation(_alert(), warnings_only=True).startswith('::warning ')
    assert format_annotation(_alert(severity='warning'), warnings_only=False).startswith(
        '::warning '
    )


def test_annotation_escapes_properties_and_message():
    alert = Alert('docs/a,b.md', 7, 2, 'CharmTech.Latin', '100% sure\nreally', 'error')
    assert format_annotation(alert, warnings_only=False) == (
        '::error file=docs/a%2Cb.md,line=7,col=2,title=CharmTech.Latin::100%25 sure%0Areally'
    )
