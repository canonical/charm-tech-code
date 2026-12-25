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

import datetime

import pytest

from charm_tech_code.release_retro import (
    _changes,
    _ci,
    _cli,
    _discussion,
    _github,
    _notes,
    _report,
)

BODY = """Some text for reviewers.

<!-- release-title:start -->

assorted fixes

<!-- release-title:end -->

<!-- release-notes:start -->

First paragraph.

Second paragraph.

<!-- release-notes:end -->
"""


def test_between_markers():
    assert _notes.between_markers(BODY, 'title') == 'assorted fixes'
    assert _notes.between_markers(BODY, 'notes') == 'First paragraph.\n\nSecond paragraph.'
    assert _notes.between_markers('no markers here', 'notes') is None


def test_paragraphs_keep_a_fenced_block_whole():
    text = 'Before.\n\n```python\na = 1\n\nb = 2\n```\n\nAfter.'
    assert _notes.paragraphs(text) == ['Before.', '```python\na = 1\n\nb = 2\n```', 'After.']


def test_compare_finds_edits_cuts_and_additions():
    draft = 'Same.\n\nThis sentence is reworded a little.\n\nThis one goes.'
    final = 'Same.\n\nThis sentence is reworded a bit.\n\nSomething completely different and new.'
    changes = _notes.compare(draft, final)
    assert [change.kind for change in changes] == ['edited', 'cut', 'added']
    assert changes[0].final == 'This sentence is reworded a bit.'
    assert changes[1].draft == 'This one goes.'
    assert changes[2].final == 'Something completely different and new.'


def test_compare_pairs_a_paragraph_that_was_moved_and_trimmed():
    draft = 'A is new. **Unsure: what does A do?**\n\nB is new.\n\nC is new.'
    final = 'B is new.\n\nC is new.\n\nA is new.'
    changes = _notes.compare(draft, final)
    assert [(change.kind, change.final) for change in changes] == [('edited', 'A is new.')]


def test_compare_of_identical_notes_is_empty():
    assert _notes.compare('One.\n\nTwo.', 'One.\n\nTwo.') == []


# A diff's context lines start with a space, so the blank ones are a lone
# space, which a triple-quoted string would hide.
PATCH = '\n'.join([
    '@@ -2,8 +2,7 @@',
    ' ## Breaking Changes',
    ' ',
    '-* Feat: Overlay the keys ([#1](u))',
    '-* Fix: Leave `departed` units out ([#2](u))',
    '+* Overlay the keys ([#1](u))',
    '+* Leave departed units out ([#2](u))',
    ' ',
    ' ## Features',
    ' ',
    '-* Run events in a worker ([#3](u))',
    '-* Compare the whole JujuVersion ([#4](u))',
    '+* Compare the whole `JujuVersion` ([#4](u))',
    ' * Unchanged ([#5](u))',
    '-* Say to approve the workflows ([#6](u))',
    '+* Say how to approve the workflows ([#6](u))',
    '+* Something new ([#7](u))',
    '',
    '',
])


def test_changelog_edits_are_classified():
    edits = _changes.from_patch(PATCH)
    assert [(edit.kind, edit.before is None, edit.after is None) for edit in edits] == [
        ('type prefix', False, False),
        ('type prefix and backticks', False, False),
        ('cut', False, True),
        ('backticks', False, False),
        ('reworded', False, False),
        ('added', True, False),
    ]


def _entry(text: str, number: int) -> str:
    link = f'https://github.com/canonical/operator/pull/{number}'
    return f'* {text} ([#{number}]({link}))'


@pytest.mark.parametrize(
    ('before', 'after', 'kind'),
    [
        ('Use JujuVersion', 'Use JujuVersion', 'moved'),
        ('Use JujuVersion', 'Use `JujuVersion`', 'moved and backticks'),
        ('Use JujuVersion', 'Compare the whole version', 'moved and reworded'),
    ],
)
def test_a_line_moved_to_another_section(before: str, after: str, kind: str):
    patch = '\n'.join([
        '@@ -1,5 +1,5 @@',
        ' ## Features',
        f'-{_entry(before, 1)}',
        f' {_entry("Unchanged", 2)}',
        ' ## Fixes',
        f'+{_entry(after, 1)}',
    ])
    assert _changes.from_patch(patch) == [
        _changes.LineEdit(kind, _entry(before, 1), _entry(after, 1))
    ]


def test_one_of_two_identical_lines_is_moved():
    entry = _entry('Use JujuVersion', 1)
    patch = f'@@ -1,3 +1,2 @@\n-{entry}\n-{entry}\n ## Fixes\n+{entry}'
    assert _changes.from_patch(patch) == [
        _changes.LineEdit('moved', entry, entry),
        _changes.LineEdit('cut', entry, None),
    ]


def test_two_identical_lines_are_both_edited():
    before = _entry('Use JujuVersion', 1)
    after = _entry('Use `JujuVersion`', 1)
    patch = f'@@ -1,2 +1,2 @@\n-{before}\n-{before}\n+{after}\n+{after}'
    assert _changes.from_patch(patch) == [_changes.LineEdit('backticks', before, after)] * 2


def test_lines_for_different_pull_requests_are_not_paired():
    before = _entry('A collection of buffering and encoding fixes', 1)
    after = _entry('A collection of small model fixes', 2)
    assert _changes.from_patch(f'@@ -1 +1 @@\n-{before}\n+{after}') == [
        _changes.LineEdit('cut', before, None),
        _changes.LineEdit('added', None, after),
    ]


def test_a_line_is_paired_when_half_of_its_link_was_corrected():
    before = _entry('Move the code', 1)
    after = before.replace('[#1]', '[#2]')
    assert _changes.from_patch(f'@@ -1 +1 @@\n-{before}\n+{after}') == [
        _changes.LineEdit('reworded', before, after)
    ]


def test_lines_without_a_link_are_paired_by_likeness():
    patch = '@@ -1,2 +1,2 @@\n-* Say to approve it\n-* Drop this\n+* Say how to approve it'
    assert [edit.kind for edit in _changes.from_patch(patch)] == ['reworded', 'cut']


def test_classify():
    assert _changes.classify('* Use JujuVersion', '* Use `JujuVersion`') == 'backticks'
    assert _changes.classify('* Feat: Add it', '* Add it') == 'type prefix'
    assert _changes.classify('* Add it', '* Feat: Add it') == 'type prefix'
    assert _changes.classify('* Feat: Add it', '* Fix: Add it') == 'type prefix'
    assert _changes.classify('* Feat: Add it', '* Add `it`') == 'type prefix and backticks'
    assert _changes.classify('* Add it', '* Add that') == 'reworded'


LOG = (
    '2026-12-17T22:43:47.8491870Z '
    '=========================== short test summary info ============================\n'
    '2026-12-17T22:43:47.8494071Z '
    'FAILED testing/tests/test_worker.py::test_too_long[a-b]\n'
    '2026-12-17T22:43:47.8494071Z '
    'ERROR test/test_x.py::TestX::test_y - RuntimeError: no\n'
    '2026-12-17T22:43:47.8494071Z '
    'FAILED testing/tests/test_worker.py::test_too_long[a-b]\n'
    '2026-12-17T22:43:47.8497008Z '
    '=========== 1 failed, 3132 passed, 148 skipped in 229.77s (0:03:49) ============\n'
    '2026-12-17T22:43:48.2931001Z '
    '##[error]Process completed with exit code 1.\n'
)


def test_failed_tests_are_read_from_the_summary():
    assert _ci.failed_tests(LOG) == [
        'testing/tests/test_worker.py::test_too_long[a-b]',
        'test/test_x.py::TestX::test_y',
    ]


def test_failure_reason_is_the_last_error_line():
    log = (
        '2026-12-17T22:11:33.7962540Z ERROR failed to bootstrap model\n'
        '2026-12-17T22:11:33.7975461Z level=ERROR msg="concierge failed"\n'
        '2026-12-17T22:11:33.8045609Z ##[error]Process completed with exit code 1.\n'
    )
    assert _ci.failure_reason(log) == 'level=ERROR msg="concierge failed"'
    assert _ci.failure_reason('nothing went wrong') == ''


def test_failed_tests_can_have_spaces_in_their_parameters():
    log = (
        'FAILED t.py::test_a[/srv/ file] - OSError: no - really\nFAILED t.py::test_a[/srv/ dir]\n'
    )
    assert _ci.failed_tests(log) == ['t.py::test_a[/srv/ file]', 't.py::test_a[/srv/ dir]']


def test_failed_tests_are_read_from_a_coloured_summary():
    log = (
        '2026-12-17T22:43:47.8494071Z '
        '\x1b[31mFAILED\x1b[0m test/test_x.py::\x1b[1mtest_y\x1b[0m - RuntimeError: no\n'
    )
    assert _ci.failed_tests(log) == ['test/test_x.py::test_y']


def test_failure_reason_ignores_the_steps_own_script():
    log = (
        '2026-12-17T22:11:33.7962540Z ##[group]Run make pack\n'
        '2026-12-17T22:11:33.7962540Z \x1b[36;1mmake pack || echo "::error::no charm"\x1b[0m\n'
        '2026-12-17T22:11:33.7962540Z ##[endgroup]\n'
        '2026-12-17T22:11:33.7975461Z make: *** [Makefile:43: pack] Error 1\n'
        '2026-12-17T22:11:33.7975461Z ##[group]Run make clean || echo "an error"\n'
        '2026-12-17T22:11:33.7975461Z ##[endgroup]\n'
    )
    assert _ci.failure_reason(log) == 'make: *** [Makefile:43: pack] Error 1'


def _fake_failed_run(monkeypatch: pytest.MonkeyPatch, error: str):
    """Fake one run with one failed job, whose log can't be read."""
    run = {
        'id': 1,
        'run_attempt': 1,
        'conclusion': 'failure',
        'name': 'ops Tests',
        'head_branch': 'release-prep-1.2.3',
        'html_url': 'https://example.com/r',
    }

    def api(path: str, *, paginate: bool = False) -> dict:
        if '/attempts/' in path:
            return {'jobs': [{'id': 2, 'name': 'unit', 'conclusion': 'failure'}]}
        return {'workflow_runs': [run]}

    def text(path: str) -> str:
        raise RuntimeError(error)

    monkeypatch.setattr(_github, 'api', api)
    monkeypatch.setattr(_github, 'text', text)


def test_a_log_that_cannot_be_read_is_reported(monkeypatch: pytest.MonkeyPatch):
    _fake_failed_run(monkeypatch, 'gh api logs failed:\ngh: Not Found (HTTP 404)')
    (failure,) = _ci.failures('canonical/operator', 'branch=release-prep-1.2.3')
    assert failure.log_error == 'gh api logs failed: gh: Not Found (HTTP 404)'
    retro = _retro(failures=[failure])
    report = _report.render(retro)
    assert "but its log couldn't be read: `gh api logs failed: gh: Not Found" in report
    assert 'before pytest reported anything' not in report


def test_history_is_read_a_day_at_a_time(monkeypatch: pytest.MonkeyPatch):
    paths: list[str] = []

    def api(path: str, *, paginate: bool = False) -> dict:
        paths.append(path)
        runs = 1000 if 'created=2026-12-01' in path else 999
        return {'workflow_runs': [{'run_attempt': 1, 'conclusion': 'success'}] * runs}

    monkeypatch.setattr(_github, 'api', api)
    found, incomplete = _ci.failures_between(
        'canonical/operator', datetime.date(2026, 11, 30), datetime.date(2026, 12, 2)
    )
    assert paths == [
        f'repos/canonical/operator/actions/runs?created={day}&per_page=100'
        for day in ('2026-11-30', '2026-12-01', '2026-12-02')
    ]
    assert found == []
    assert incomplete == [datetime.date(2026, 12, 1)]


def test_history_goes_up_to_today(monkeypatch: pytest.MonkeyPatch):
    today = datetime.datetime.now(datetime.timezone.utc).date()
    failure = _failure('a.py::test_b', 'main')
    ranges: list[tuple[datetime.date, datetime.date]] = []

    def failures_between(repo: str, first: datetime.date, last: datetime.date):
        ranges.append((first, last))
        return [failure], [first]

    monkeypatch.setattr(_ci, 'failures_between', failures_between)
    since = datetime.date(2026, 12, 1)
    assert _cli._history('canonical/operator', since) == ({'a.py::test_b': [failure]}, [since])
    assert ranges[0][0] == since
    # The date can change while the test runs.
    assert ranges[0][1] - today <= datetime.timedelta(days=1)
    assert ranges[0][1] >= today


def test_incomplete_days_are_reported():
    retro = _retro(failures=[])
    assert 'at most 1,000 runs' not in _report.render(retro)
    retro.history = {}
    retro.history_since = '2026-12-01'
    retro.history_incomplete = ['2026-12-01', '2026-12-03']
    assert 'failures on 2026-12-01, 2026-12-03.' in _report.render(retro)


def _fake_attempts(
    monkeypatch: pytest.MonkeyPatch, conclusion: str, attempts: list[dict[str, str]]
):
    """Fake one run, from each attempt's job conclusions by job name.

    Each job that fails has one failed test, named after the job.
    """
    run = {
        'id': 1,
        'run_attempt': len(attempts),
        'conclusion': conclusion,
        'name': 'ops Tests',
        'head_branch': 'release-prep-1.2.3',
        'html_url': 'https://example.com/r',
    }

    def api(path: str, *, paginate: bool = False) -> dict:
        if '/attempts/' not in path:
            return {'workflow_runs': [run]}
        attempt = int(path.split('/attempts/')[1].split('/')[0])
        jobs = attempts[attempt - 1].items()
        return {'jobs': [{'id': name, 'name': name, 'conclusion': c} for name, c in jobs]}

    def text(path: str) -> str:
        name = path.split('/jobs/')[1].split('/')[0]
        return f'FAILED t.py::test_{name} - no\n'

    monkeypatch.setattr(_github, 'api', api)
    monkeypatch.setattr(_github, 'text', text)


@pytest.mark.parametrize(
    ('conclusion', 'attempts', 'expected'),
    [
        pytest.param(
            'success',
            [{'a': 'failure', 'b': 'success'}, {'a': 'success', 'b': 'success'}],
            [('a', 1, True)],
            id='passed when retried',
        ),
        pytest.param(
            'failure',
            [{'a': 'failure', 'b': 'success'}, {'a': 'success', 'b': 'failure'}],
            [('a', 1, True), ('b', 2, False)],
            id='another job failed in the retry',
        ),
        pytest.param(
            'failure',
            [{'a': 'failure'}, {'a': 'failure'}],
            [('a', 1, False), ('a', 2, False)],
            id='never passed',
        ),
        pytest.param('failure', [{'a': 'failure'}], [('a', 1, False)], id='not retried'),
        pytest.param('success', [{'a': 'success'}], [], id='never failed'),
    ],
)
def test_a_job_recovers_if_it_passed_in_a_later_attempt(
    monkeypatch: pytest.MonkeyPatch,
    conclusion: str,
    attempts: list[dict[str, str]],
    expected: list[tuple[str, int, bool]],
):
    _fake_attempts(monkeypatch, conclusion, attempts)
    failures = _ci.failures('canonical/operator', 'branch=release-prep-1.2.3')
    assert [(f.job, f.attempt, f.recovered) for f in failures] == expected
    assert [f.tests for f in failures] == [(f't.py::test_{f.job}',) for f in failures]


def test_open_issues_are_matched_by_test_name(monkeypatch: pytest.MonkeyPatch):
    paths: list[str] = []

    def api(path: str, *, paginate: bool = False) -> list[dict]:
        paths.append(path)
        return [
            {'number': 1, 'title': '`test_a` is flaky', 'body': None},
            {'number': 2, 'title': 'Slow', 'body': 'See t.py::test_a[x] and test_b.'},
            {'number': 3, 'title': 'Another test', 'body': 'test_a_longer_name fails'},
            {'number': 4, 'title': 'Fix test_a', 'body': '', 'pull_request': {}},
        ]

    monkeypatch.setattr(_github, 'api', api)
    issues = _ci.open_issues('canonical/operator', ['test_b', 'test_a', 'test_c', 'test_a'])
    assert issues == {
        'test_a': [(1, '`test_a` is flaky'), (2, 'Slow')],
        'test_b': [(2, 'Slow')],
        'test_c': [],
    }
    assert paths == ['repos/canonical/operator/issues?state=open&per_page=100']


def test_open_issues_are_not_read_without_a_failed_test(monkeypatch: pytest.MonkeyPatch):
    def api(path: str, *, paginate: bool = False) -> list[dict]:
        raise AssertionError('nothing to look for')

    monkeypatch.setattr(_github, 'api', api)
    assert _ci.open_issues('canonical/operator', []) == {}


def test_text_allows_escape_codes(monkeypatch: pytest.MonkeyPatch):
    calls: list[list[str]] = []

    def run(args: list[str]) -> str:
        calls.append(args)
        return 'log'

    monkeypatch.setattr(_github, '_run', run)
    assert _github.text('logs') == 'log'
    assert calls == [['gh', 'api', 'logs', '--allow-escape-sequences']]


def test_text_works_with_a_gh_that_lacks_the_flag(monkeypatch: pytest.MonkeyPatch):
    def run(args: list[str]) -> str:
        if '--allow-escape-sequences' in args:
            raise RuntimeError('gh api logs failed: unknown flag: --allow-escape-sequences')
        return 'log'

    monkeypatch.setattr(_github, '_run', run)
    assert _github.text('logs') == 'log'


def test_text_raises_any_other_error(monkeypatch: pytest.MonkeyPatch):
    def run(args: list[str]) -> str:
        raise RuntimeError('gh api logs failed: gh: Not Found (HTTP 404)')

    monkeypatch.setattr(_github, '_run', run)
    with pytest.raises(RuntimeError, match='404'):
        _github.text('logs')


def test_test_name():
    assert _ci.test_name('a/b.py::TestX::test_y[1-2]') == 'test_y'


@pytest.mark.parametrize(
    'body',
    [
        pytest.param('```suggestion\n* A line\n```', id='one line'),
        pytest.param('```suggestion\r\n```', id='empty'),
        pytest.param('```suggestion\n```shell\n```', id='opens a fenced block'),
        pytest.param('````suggestion\nRun.\n\n```\nx\n```\n````', id='longer fence'),
        pytest.param('```suggestion\na\n```\n\n```suggestion\nb\n```', id='two'),
    ],
)
def test_suggestion_only(body: str):
    assert _discussion.is_suggestion_only(body)


@pytest.mark.parametrize(
    'body',
    [
        pytest.param('Looks good.', id='no suggestion'),
        pytest.param('Why?\n\n```suggestion\n```', id='text before'),
        pytest.param('```suggestion\nx\n```\nWhy?', id='text after'),
        pytest.param('```suggestion\nx\n```\nWhy?\n```python\ny\n```', id='text between'),
        pytest.param('```python\ny\n```', id='another kind of block'),
    ],
)
def test_not_only_a_suggestion(body: str):
    assert not _discussion.is_suggestion_only(body)


def _user(login: str, kind: str = 'User') -> dict:
    return {'login': login, 'type': kind}


def test_remarks_leave_out_bots_and_bare_suggestions():
    comments = [
        {
            'user': _user('github-actions[bot]', 'Bot'),
            'created_at': '1',
            'html_url': 'c1',
            'body': '## Hyrum: report',
        },
        {'user': _user('alice'), 'created_at': '3', 'html_url': 'c2', 'body': 'Looks good.'},
    ]
    reviews = [
        {'user': _user('bob'), 'submitted_at': '2', 'html_url': 'r1', 'body': 'One thing.'},
        {'user': _user('bob'), 'submitted_at': '4', 'html_url': 'r2', 'body': ''},
    ]
    inline = [
        {
            'user': _user('alice'),
            'created_at': '5',
            'html_url': 'i1',
            'body': '```suggestion\nx\n```',
            'path': 'CHANGES.md',
        },
        {
            'user': _user('alice'),
            'created_at': '0',
            'html_url': 'i2',
            'body': 'Cut this.',
            'path': 'CHANGES.md',
        },
    ]
    remarks, suggestions = _discussion.remarks(comments, reviews, inline)
    assert [remark.url for remark in remarks] == ['i2', 'r1', 'c2']
    assert remarks[0].path == 'CHANGES.md'
    assert suggestions == 1
    assert _discussion.bot_reports(comments) == [('github-actions[bot]', 'Hyrum: report', 'c1')]


@pytest.mark.parametrize('login', ['chapman-von-monty', 'prints-charming-bot'])
def test_a_bot_with_a_user_account_is_a_bot(login: str):
    comments = [
        {'user': _user(login), 'created_at': '1', 'html_url': 'c1', 'body': '## Verdict\n\nNo.'}
    ]
    assert _discussion.remarks(comments, [], []) == ([], 0)
    assert _discussion.bot_reports(comments) == [(login, 'Verdict', 'c1')]


def test_bot_reports_name_the_bot():
    retro = _retro(failures=[])
    retro.bot_reports = [('some-bot', 'Verdict', 'https://example.com/c')]
    assert '`some-bot` posted [Verdict](https://example.com/c).' in _report.render(retro)


@pytest.mark.parametrize(
    ('nodes', 'expected'), [([{'diff': 'The draft.'}], 'The draft.'), ([], None)]
)
def test_first_body(monkeypatch: pytest.MonkeyPatch, nodes: list[dict], expected: str | None):
    queries: list[str] = []

    def graphql(query: str, **variables: str | int) -> dict:
        queries.append(query)
        assert variables == {'owner': 'canonical', 'name': 'operator', 'number': 1}
        return {'repository': {'pullRequest': {'userContentEdits': {'nodes': nodes}}}}

    monkeypatch.setattr(_github, 'graphql', graphql)
    assert _cli._first_body('canonical/operator', 1) == expected
    # The newest edit is first.
    assert 'userContentEdits(last: 1)' in queries[0]


def _fake_releases(monkeypatch: pytest.MonkeyPatch, bodies: dict[str, str], error: str):
    def api(path: str, *, paginate: bool = False) -> dict:
        tag = path.rsplit('/', 1)[1]
        if tag not in bodies:
            raise RuntimeError(f'gh api {path} failed: {error}')
        return {'html_url': f'https://example.com/{tag}', 'body': bodies[tag]}

    monkeypatch.setattr(_github, 'api', api)


@pytest.mark.parametrize('tag', ['1.2.3', 'v1.2.3'])
def test_release_is_found_by_either_tag(monkeypatch: pytest.MonkeyPatch, tag: str):
    _fake_releases(monkeypatch, {tag: 'The\nnotes.'}, 'gh: Not Found (HTTP 404)')
    url = f'https://example.com/{tag}'
    assert _cli._release('canonical/operator', '1.2.3', 'The notes.') == (url, True)
    assert _cli._release('canonical/operator', '1.2.3', 'Other notes.') == (url, False)


def test_release_that_does_not_exist(monkeypatch: pytest.MonkeyPatch):
    _fake_releases(monkeypatch, {}, 'gh: Not Found (HTTP 404)')
    assert _cli._release('canonical/operator', '1.2.3', 'The notes.') == (None, None)


def test_release_that_cannot_be_read_is_an_error(monkeypatch: pytest.MonkeyPatch):
    _fake_releases(monkeypatch, {}, 'error connecting to api.github.com')
    with pytest.raises(RuntimeError, match='error connecting'):
        _cli._release('canonical/operator', '1.2.3', 'The notes.')


def test_documents_splits_concatenated_pages():
    assert _github._documents('[1, 2][3]\n{"a": [4]}\n') == [[1, 2], [3], {'a': [4]}]


def _retro(failures: list[_ci.Failure]) -> _report.Retro:
    """Return a report with nothing in it but some failures."""
    return _report.Retro(
        repo='canonical/operator',
        number=1,
        url='https://github.com/canonical/operator/pull/1',
        version='1.2.3',
        draft_title=None,
        final_title=None,
        draft_notes=None,
        final_notes=None,
        release_url=None,
        release_has_notes=None,
        changelog=[],
        remarks=[],
        suggestions=0,
        bot_reports=[],
        failures=failures,
        issues={},
    )


def test_render():
    retro = _report.Retro(
        repo='canonical/operator',
        number=1,
        url='https://github.com/canonical/operator/pull/1',
        version='1.2.3',
        draft_title='a title',
        final_title='a better title',
        draft_notes='Kept.\n\nGone.',
        final_notes='Kept.',
        release_url='https://example.com/release',
        release_has_notes=False,
        changelog=[_changes.LineEdit('backticks', '* Use X', '* Use `X`')],
        remarks=[_discussion.Remark('alice', 'https://example.com/c', 'Why?')],
        suggestions=2,
        bot_reports=[],
        failures=[
            _ci.Failure(
                'ops Tests',
                'release-prep-1.2.3',
                'https://example.com/r',
                1,
                'test',
                ('a.py::test_b',),
                True,
            ),
            _ci.Failure(
                'Integration',
                'release-prep-1.2.3',
                'https://example.com/i',
                1,
                'k8s',
                (),
                False,
                'bootstrap failed',
            ),
        ],
        issues={'test_b': [(42, 'test_b is flaky')]},
        history={'a.py::test_b': []},
        history_since='2026-12-01',
    )
    report = _report.render(retro)
    assert '> a better title' in report
    assert '2 words drafted, and 1 in the final notes. 0 paragraphs edited, 1 cut' in report
    assert '### Cut\n\n> Gone.' in report
    assert "doesn't contain the notes as merged" in report
    assert '- * Use X\n+ * Use `X`' in report
    assert 'There were also 2 suggested edits' in report
    assert 'Tracked in #42 (test_b is flaky).' in report
    assert 'It has not failed anywhere else since 2026-12-01.' in report
    assert 'The last error was: `bootstrap failed`' in report


def _failure(test: str, branch: str) -> _ci.Failure:
    return _ci.Failure('ops Tests', branch, 'https://example.com', 1, 'test', (test,), False)


def test_repeat_failures_are_on_more_than_one_branch():
    history = {
        'a.py::test_often': [_failure('a.py::test_often', b) for b in ('main', 'x', 'y')],
        'a.py::test_twice': [_failure('a.py::test_twice', b) for b in ('main', 'x')],
        'a.py::test_one_branch': [_failure('a.py::test_one_branch', 'x')] * 5,
        'a.py::test_on_release': [_failure('a.py::test_on_release', b) for b in ('main', 'x')],
    }
    assert _report.repeat_failures(history, exclude={'a.py::test_on_release'}) == [
        'a.py::test_often',
        'a.py::test_twice',
    ]
