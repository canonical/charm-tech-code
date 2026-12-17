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


"""The console script end to end, in a throwaway git repository."""

from __future__ import annotations

import os
import pathlib
import subprocess

import pytest

from charm_tech_code.docs_lint import _cli, _vale


def _git(repo: pathlib.Path, *args: str) -> None:
    subprocess.run(
        ['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.com', *args],  # ruff: ignore[start-process-with-partial-path]
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> pathlib.Path:
    """A repository whose `origin/main` has a page with an existing Latin abbreviation."""
    for name in ('GITHUB_BASE_REF', 'GITHUB_ACTIONS'):
        monkeypatch.delenv(name, raising=False)
    # Leave the developer's own git settings out, such as signing commits.
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', os.devnull)
    monkeypatch.setenv('GIT_CONFIG_NOSYSTEM', '1')
    _git(tmp_path, 'init', '-q', '-b', 'main')
    docs = tmp_path / 'docs'
    docs.mkdir()
    (docs / 'page.md').write_text('# Page\n\nOld text, e.g. this.\n')
    (tmp_path / 'notes.txt').write_text('Not docs, e.g. this.\n')
    _git(tmp_path, 'add', '.')
    _git(tmp_path, 'commit', '-q', '-m', 'Base')
    _git(tmp_path, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
    # The change: one new error, one new warning, an untracked new page, and
    # a non-docs file that would fail if it were checked.
    (docs / 'page.md').write_text(
        '# Page\n\nOld text, e.g. this.\n\nNew text via SSH.\n\nNote that it works.\n'
    )
    (docs / 'new.md').write_text('# New\n\nAll good here.\n')
    (tmp_path / 'notes.txt').write_text('Not docs, e.g. this, via that.\n')
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.usefixtures('vale_binary', 'repo')
def test_reports_only_added_lines_and_fails_on_an_error(capsys: pytest.CaptureFixture[str]):
    assert _cli.main([]) == 1
    out, err = capsys.readouterr()
    assert out.splitlines() == [
        "docs/page.md:5: [CharmTech.Latin] Use 'with', 'through', 'using' or 'in' instead of "
        "'via'.",
        "docs/page.md:7: [CharmTech.NoteThat] Cut 'Note that': start with what the reader should "
        'know.',
    ]
    assert 'in 2 files' in err
    assert '{vale-ignore}' in err


@pytest.mark.usefixtures('vale_binary', 'repo')
def test_warnings_only_reports_but_passes(capsys: pytest.CaptureFixture[str]):
    assert _cli.main(['--warnings-only']) == 0
    out, _ = capsys.readouterr()
    assert len(out.splitlines()) == 2


@pytest.mark.usefixtures('vale_binary', 'repo')
def test_all_lines_on_a_named_file(capsys: pytest.CaptureFixture[str]):
    assert _cli.main(['--all-lines', 'docs/page.md']) == 1
    out, _ = capsys.readouterr()
    assert [line.split(' ', 1)[0] for line in out.splitlines()] == [
        'docs/page.md:3:',
        'docs/page.md:5:',
        'docs/page.md:7:',
    ]


@pytest.mark.usefixtures('vale_binary', 'repo')
def test_warning_alone_passes(repo: pathlib.Path, capsys: pytest.CaptureFixture[str]):
    (repo / 'docs' / 'page.md').write_text('# Page\n\nOld text, e.g. this.\n\nNote that.\n')
    assert _cli.main([]) == 0
    out, _ = capsys.readouterr()
    assert '[CharmTech.NoteThat]' in out


@pytest.mark.usefixtures('vale_binary', 'repo')
def test_github_actions_annotations(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    monkeypatch.setenv('GITHUB_BASE_REF', 'main')
    assert _cli.main(['docs']) == 1
    out, _ = capsys.readouterr()
    assert '::error file=docs/page.md,line=5,' in out
    assert '::warning file=docs/page.md,line=7,' in out


@pytest.mark.usefixtures('repo')
def test_paths_outside_the_change_mean_nothing_to_check(
    repo: pathlib.Path, capsys: pytest.CaptureFixture[str]
):
    (repo / 'other').mkdir()
    assert _cli.main(['other']) == 0
    _, err = capsys.readouterr()
    assert 'no changed Markdown or reST files' in err


@pytest.mark.usefixtures('repo')
def test_unknown_base_is_a_usage_error(capsys: pytest.CaptureFixture[str]):
    assert _cli.main(['--base', 'origin/nope']) == 2
    _, err = capsys.readouterr()
    assert 'origin/nope is not a commit here' in err


@pytest.mark.usefixtures('repo')
def test_missing_path_is_a_usage_error(capsys: pytest.CaptureFixture[str]):
    assert _cli.main(['--all-lines', 'docs/missing.md']) == 2
    _, err = capsys.readouterr()
    assert 'docs/missing.md: no such file or directory' in err


@pytest.mark.usefixtures('vale_binary')
def test_a_lone_carriage_return_keeps_the_line_numbers(
    repo: pathlib.Path, capsys: pytest.CaptureFixture[str]
):
    # Vale takes a lone carriage return for a line break, and git doesn't,
    # so an alert after one is only kept if the diff is counted Vale's way.
    (repo / 'docs' / 'page.md').write_bytes(
        b'# Page\n\nOld text, e.g. this.\n\nOne\r and a half.\nTwo.\nNew text via SSH.\n'
    )
    assert _cli.main([]) == 1
    out, _ = capsys.readouterr()
    assert [line.split(' ', 1)[0] for line in out.splitlines()] == ['docs/page.md:8:']


def _reported(out: str) -> list[str]:
    return [line.split(' ', 1)[0] for line in out.splitlines()]


@pytest.mark.usefixtures('vale_binary')
def test_github_base_ref_names_the_base(
    repo: pathlib.Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    # The release branch already has the new error line, so against it only
    # the warning is new. Against origin/main, the fallback, both would be.
    page = repo / 'docs' / 'page.md'
    page.write_text('# Page\n\nOld text, e.g. this.\n\nNew text via SSH.\n')
    _git(repo, 'commit', '-q', '-am', 'Release')
    _git(repo, 'update-ref', 'refs/remotes/origin/release', 'HEAD')
    page.write_text('# Page\n\nOld text, e.g. this.\n\nNew text via SSH.\n\nNote that it works.\n')
    monkeypatch.setenv('GITHUB_BASE_REF', 'release')
    assert _cli.main([]) == 0
    out, _ = capsys.readouterr()
    assert _reported(out) == ['docs/page.md:7:']


@pytest.mark.usefixtures('vale_binary')
def test_run_from_a_subdirectory(
    repo: pathlib.Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(repo / 'docs')
    assert _cli.main(['.']) == 1
    out, _ = capsys.readouterr()
    assert _reported(out) == ['docs/page.md:5:', 'docs/page.md:7:']


@pytest.mark.usefixtures('vale_binary')
def test_a_renamed_page_reports_only_its_added_lines(
    repo: pathlib.Path, capsys: pytest.CaptureFixture[str]
):
    # Git finds renames by default, so turn that off, as a user's config
    # can: the check has to find them anyway.
    _git(repo, 'config', 'diff.renames', 'false')
    _git(repo, 'checkout', '--', 'docs/page.md')
    (repo / 'docs' / 'new.md').unlink()
    _git(repo, 'mv', 'docs/page.md', 'docs/moved.md')
    with (repo / 'docs' / 'moved.md').open('a') as f:
        f.write('\nNew text via SSH.\n')
    assert _cli.main([]) == 1
    out, _ = capsys.readouterr()
    assert _reported(out) == ['docs/moved.md:5:']


@pytest.mark.usefixtures('vale_binary')
def test_all_lines_skips_build_and_dependency_directories(
    repo: pathlib.Path, capsys: pytest.CaptureFixture[str]
):
    for name in ('_build', 'node_modules'):
        (repo / 'docs' / name).mkdir()
        (repo / 'docs' / name / 'page.md').write_text('# Built\n\nBuilt, e.g. this.\n')
    assert _cli.main(['--all-lines', 'docs']) == 1
    out, _ = capsys.readouterr()
    assert _reported(out) == ['docs/page.md:3:', 'docs/page.md:5:', 'docs/page.md:7:']


@pytest.mark.usefixtures('vale_binary')
def test_a_broken_untracked_link_is_skipped(
    repo: pathlib.Path, capsys: pytest.CaptureFixture[str]
):
    _git(repo, 'checkout', '--', 'docs/page.md')
    (repo / 'docs' / 'new.md').unlink()
    (repo / 'docs' / 'gone.md').symlink_to('nowhere.md')
    assert _cli.main([]) == 0
    _, err = capsys.readouterr()
    assert 'no changed Markdown or reST files' in err


@pytest.mark.usefixtures('repo')
def test_an_unsupported_platform_is_exit_status_2(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    def unsupported() -> str:
        raise RuntimeError("Architecture 's390x' is not supported.")

    monkeypatch.delenv('DOCS_LINT_VALE', raising=False)
    monkeypatch.setattr(_vale, 'download_vale_if_missing', unsupported)
    assert _cli.main([]) == 2
    _, err = capsys.readouterr()
    assert 'could not fetch the Vale binary' in err
