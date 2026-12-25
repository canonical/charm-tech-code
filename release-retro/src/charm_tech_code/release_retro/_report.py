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
"""The report, as Markdown."""

from __future__ import annotations

import collections
import dataclasses

from . import _changes, _ci, _discussion, _notes


@dataclasses.dataclass
class Retro:
    """Everything the report is written from."""

    repo: str
    number: int
    url: str
    version: str
    draft_title: str | None
    final_title: str | None
    draft_notes: str | None
    final_notes: str | None
    release_url: str | None
    release_has_notes: bool | None
    changelog: list[_changes.LineEdit]
    remarks: list[_discussion.Remark]
    suggestions: int
    bot_reports: list[tuple[str, str, str]]
    failures: list[_ci.Failure]
    issues: dict[str, list[tuple[int, str]]]
    history: dict[str, list[_ci.Failure]] | None = None
    history_since: str | None = None
    history_incomplete: list[str] = dataclasses.field(default_factory=list)


def render(retro: Retro) -> str:
    """Return the whole report."""
    parts = [
        f'# What changed in the {retro.version} release pull request\n\n'
        f'[{retro.repo}#{retro.number}]({retro.url}), '
        'compared with what the release workflow drafted.',
        _title(retro),
        _notes_section(retro),
        _changelog(retro.changelog),
        _discussion_section(retro),
        _failures(retro),
    ]
    return '\n\n'.join(part for part in parts if part) + '\n'


def _quote(text: str) -> str:
    return '\n'.join(f'> {line}' if line else '>' for line in text.splitlines())


def _title(retro: Retro) -> str:
    if retro.draft_title is None or retro.final_title is None:
        return '## Title\n\nThe description has no title markers, so there is nothing to compare.'
    if retro.draft_title == retro.final_title:
        return f'## Title\n\nKept as drafted: {retro.final_title}'
    return (
        f'## Title\n\nDrafted:\n\n{_quote(retro.draft_title)}'
        f'\n\nPublished:\n\n{_quote(retro.final_title)}'
    )


def _notes_section(retro: Retro) -> str:
    if retro.draft_notes is None or retro.final_notes is None:
        return '## Notes\n\nThe description has no notes markers, so there is nothing to compare.'
    changes = _notes.compare(retro.draft_notes, retro.final_notes)
    counts = collections.Counter(change.kind for change in changes)
    lines = [
        '## Notes',
        f'{_notes.word_count(retro.draft_notes)} words drafted, and '
        f'{_notes.word_count(retro.final_notes)} in the final notes. '
        f'{counts["edited"]} paragraphs edited, {counts["cut"]} cut and {counts["added"]} added.',
    ]
    if retro.release_has_notes is False:
        lines.append(
            f"The [published release]({retro.release_url}) doesn't contain the notes as merged, "
            'so they were edited again after the draft release was created. '
            'Those edits are not compared here.'
        )
    for change in changes:
        if change.kind == 'edited':
            assert change.draft is not None and change.final is not None
            lines.append(
                f'### Edited\n\n{_quote(change.draft)}\n\nbecame\n\n{_quote(change.final)}'
            )
        elif change.kind == 'cut':
            assert change.draft is not None
            lines.append(f'### Cut\n\n{_quote(change.draft)}')
        else:
            assert change.final is not None
            lines.append(f'### Added\n\n{_quote(change.final)}')
    return '\n\n'.join(lines)


def _changelog(edits: list[_changes.LineEdit]) -> str:
    if not edits:
        return '## Changelog\n\nNo changelog lines were edited.'
    by_kind: dict[str, list[_changes.LineEdit]] = collections.defaultdict(list)
    for edit in edits:
        by_kind[edit.kind].append(edit)
    lines = [
        '## Changelog',
        ', '.join(f'{len(group)} {kind}' for kind, group in by_kind.items()) + '.',
    ]
    for kind, group in by_kind.items():
        diff: list[str] = []
        for edit in group:
            if edit.before is not None:
                diff.append(f'- {edit.before}')
            if edit.after is not None:
                diff.append(f'+ {edit.after}')
        lines.append(f'### {kind.capitalize()}\n\n```diff\n' + '\n'.join(diff) + '\n```')
    return '\n\n'.join(lines)


def _discussion_section(retro: Retro) -> str:
    lines = ['## Discussion']
    if not retro.remarks:
        lines.append('Nobody commented, apart from suggested edits.')
    for remark in retro.remarks:
        where = f' on `{remark.path}`' if remark.path else ''
        lines.append(f'[{remark.author}]({remark.url}){where}:\n\n{_quote(remark.body)}')
    if retro.suggestions:
        lines.append(
            f'There were also {retro.suggestions} suggested edits with nothing else said. '
            'Any that were accepted are in the sections above.'
        )
    for login, heading, url in retro.bot_reports:
        lines.append(f'`{login}` posted [{heading or "a comment"}]({url}).')
    return '\n\n'.join(lines)


# How many other failing tests the history section lists, at most.
_REPEAT_LIMIT = 10


def repeat_failures(history: dict[str, list[_ci.Failure]], exclude: set[str]) -> list[str]:
    """Return the tests that failed on more than one branch, most failures first.

    A test that fails on several branches is probably flaky, or broken on the
    default branch, even if it passed on the release branch this time.
    """
    repeats = [
        test
        for test, failures in history.items()
        if test not in exclude and len({failure.branch for failure in failures}) > 1
    ]
    repeats.sort(key=lambda test: len(history[test]), reverse=True)
    return repeats[:_REPEAT_LIMIT]


def _failures(retro: Retro) -> str:
    lines = ['## Failed checks on the release branch']
    if not retro.failures:
        lines.append('Nothing failed, including attempts that were retried.')
        lines.extend([*_repeats(retro), *_incomplete(retro)])
        return '\n\n'.join(lines)
    for title, recovered in (('Passed when retried', True), ('Still failing', False)):
        group = [failure for failure in retro.failures if failure.recovered is recovered]
        if not group:
            continue
        lines.append(f'### {title}\n\n' + '\n'.join(_failure_lines(retro, group)))
    lines.extend([*_repeats(retro), *_incomplete(retro)])
    return '\n\n'.join(lines)


def _incomplete(retro: Retro) -> list[str]:
    if not retro.history_incomplete:
        return []
    return [
        'GitHub returns at most 1,000 runs for a day, so the counts may leave out some of '
        f'the failures on {", ".join(retro.history_incomplete)}.'
    ]


def _failure_lines(retro: Retro, group: list[_ci.Failure]) -> list[str]:
    by_test: dict[str, list[_ci.Failure]] = collections.defaultdict(list)
    # A job with no failed tests to name, gathered across its retries. Attempts
    # whose log couldn't be read are kept apart from those that failed outside
    # pytest.
    no_tests: dict[tuple[str, str, str], list[_ci.Failure]] = collections.defaultdict(list)
    for failure in group:
        if not failure.tests:
            no_tests[failure.workflow, failure.job, failure.log_error].append(failure)
        for test in failure.tests:
            by_test[test].append(failure)
    lines: list[str] = []
    for test, failures in by_test.items():
        runs = ', '.join(
            f'[{f.workflow}, {f.job}, attempt {f.attempt}]({f.url})' for f in failures
        )
        name = _ci.test_name(test)
        issues = retro.issues.get(name, [])
        if issues:
            tracked = (
                'Tracked in ' + ', '.join(f'#{number} ({title})' for number, title in issues) + '.'
            )
        else:
            tracked = 'No open issue mentions it.'
        lines.append(f'* `{test}` failed in {runs}. {tracked}{_history(retro, test)}')
    for (workflow, job, log_error), failures in no_tests.items():
        attempts = ', '.join(
            f'[{f.attempt}]({f.url})' for f in sorted(failures, key=lambda f: f.attempt)
        )
        label = 'attempt' if len(failures) == 1 else 'attempts'
        if log_error:
            lines.append(
                f'* {workflow}, {job}, failed in {label} {attempts}, '
                f"but its log couldn't be read: `{log_error}`"
            )
            continue
        reason = failures[-1].reason
        said = f' The last error was: `{reason}`' if reason else ''
        lines.append(
            f'* {workflow}, {job}, failed before pytest reported anything, '
            f'in {label} {attempts}.{said}'
        )
    return lines


def _repeats(retro: Retro) -> list[str]:
    if retro.history is None:
        return []
    exclude = {test for failure in retro.failures for test in failure.tests}
    repeats = repeat_failures(retro.history, exclude)
    if not repeats:
        return []
    lines: list[str] = []
    for test in repeats:
        issues = retro.issues.get(_ci.test_name(test), [])
        if issues:
            tracked = 'Tracked in ' + ', '.join(f'#{n} ({title})' for n, title in issues) + '.'
        else:
            tracked = 'No open issue mentions it.'
        lines.append(f'* `{test}`.{_history(retro, test)} {tracked}')
    return [
        f'### Failing elsewhere since {retro.history_since}\n\n'
        "Tests that didn't fail on the release branch, but have failed on more than one "
        'other branch, so are probably flaky, or broken on the default branch.\n\n'
        + '\n'.join(lines)
    ]


def _history(retro: Retro, test: str) -> str:
    if retro.history is None:
        return ''
    seen = retro.history.get(test, [])
    branches = sorted({failure.branch for failure in seen})
    if not seen:
        return f' It has not failed anywhere else since {retro.history_since}.'
    return (
        f' Since {retro.history_since}, it has failed {len(seen)} times, on '
        + ', '.join(f'`{branch}`' for branch in branches)
        + '.'
    )
