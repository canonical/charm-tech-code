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


"""The `docs-lint` console script: changed docs in, alerts on added lines out.

**This module is the package's I/O boundary.** It runs git to find the
changed files and the lines they add, runs Vale on those files, and prints
what is left after the filter. Everything it calls in `_diff` and `_report`
is text in, text out.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
from collections.abc import Sequence

from ._diff import added_lines
from ._report import (
    exit_status,
    format_alert,
    format_annotation,
    keep_added,
    summary,
)
from ._vale import ValeError, run_vale

SUFFIXES = ('.md', '.rst')
PATHSPECS = ('*.md', '*.rst')
# Directories a walk over a named directory skips: build output, virtual
# environments and the starter pack's own tooling, none of it docs anyone
# writes. Anything whose name starts with a dot is skipped too.
SKIP_DIRS = frozenset({'_build', '_dev', 'node_modules', 'venv', '__pycache__'})


class UsageError(Exception):
    """Something the caller can fix: a bad ref, a missing path, too little history."""


def _git(*args: str, cwd: str | None = None) -> str:
    # `git` is called by name so that PATH resolves it, as `gh` is in
    # ai-failure-notifier. `args` is built in this module.
    try:
        result = subprocess.run(
            ['git', *args],  # ruff: ignore[start-process-with-partial-path]
            cwd=cwd,
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        raise UsageError(f'could not run git: {exc}') from exc
    if result.returncode != 0:
        stderr = result.stderr.decode('utf-8', errors='replace')
        raise UsageError(f'git {" ".join(args)}: {stderr.strip()}')
    # Decoded by hand rather than with `text=True`, which would turn a lone
    # carriage return inside a line of a diff into a newline.
    return result.stdout.decode('utf-8', errors='surrogateescape')


def _ref_exists(ref: str) -> bool:
    try:
        _git('rev-parse', '--verify', '--quiet', f'{ref}^{{commit}}')
    except UsageError:
        return False
    return True


def _default_base() -> str:
    """Return the ref to compare with when `--base` is not given.

    In a `pull_request` workflow, GitHub sets `GITHUB_BASE_REF` to the
    branch the pull request targets. Otherwise it is the remote's default
    branch, or `main` or `master` on `origin` if the clone does not record
    one.
    """
    base_ref = os.environ.get('GITHUB_BASE_REF')
    if base_ref:
        return f'origin/{base_ref}'
    for ref in ('origin/HEAD', 'origin/main', 'origin/master'):
        if _ref_exists(ref):
            return ref
    raise UsageError('no origin/main or origin/master here: name the base with --base')


def _merge_base(base: str) -> str:
    if not _ref_exists(base):
        raise UsageError(
            f'{base} is not a commit here. Fetch it, or name another with --base. '
            'In a workflow, check out with `fetch-depth: 0`.'
        )
    try:
        return _git('merge-base', base, 'HEAD').strip()
    except UsageError:
        raise UsageError(
            f'no merge base between {base} and HEAD: the clone is probably shallow. '
            'Fetch more history (`git fetch --unshallow`, or `fetch-depth: 0` in a workflow).'
        ) from None


def _changed_lines(merge_base: str) -> dict[str, set[int]]:
    """Return the lines added to Markdown and reST files since `merge_base`.

    The diff is from the merge base to the working tree, not to HEAD, so
    edits an author has not committed yet are checked too. Files git does
    not track yet, and does not ignore, count as wholly added.
    """
    diff = _git(
        'diff',
        '-U0',
        '--no-color',
        '--no-ext-diff',
        '--src-prefix=a/',
        '--dst-prefix=b/',
        '-M',
        '--diff-filter=d',
        merge_base,
        '--',
        *PATHSPECS,
    )
    added = added_lines(diff)
    untracked = _git('ls-files', '--others', '--exclude-standard', '-z', '--', *PATHSPECS)
    for path in filter(None, untracked.split('\0')):
        # A broken link, say, has no text to check.
        if os.path.isfile(path):
            added[path] = _all_lines(path)
    return {p: lines for p, lines in added.items() if lines and p.endswith(SUFFIXES)}


def _all_lines(path: str) -> set[int]:
    with open(path, encoding='utf-8', errors='replace') as f:
        return set(range(1, sum(1 for _ in f) + 1))


def _expand(paths: Sequence[str]) -> list[str]:
    """Return the Markdown and reST files named, or under the directories named."""
    files: list[str] = []
    for name in paths:
        path = pathlib.Path(name)
        if path.is_file():
            files.append(path.as_posix())
        elif path.is_dir():
            for root, dirs, names in os.walk(path):
                dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d not in SKIP_DIRS)
                files.extend(
                    (pathlib.Path(root) / n).as_posix()
                    for n in sorted(names)
                    if n.endswith(SUFFIXES)
                )
        else:
            raise UsageError(f'{name}: no such file or directory')
    return list(dict.fromkeys(files))


def _under(path: str, roots: Sequence[str]) -> bool:
    parts = pathlib.PurePosixPath(path).parts
    for root in roots:
        root_parts = pathlib.PurePosixPath(pathlib.Path(root).as_posix()).parts
        if root_parts in ((), ('.',)) or parts[: len(root_parts)] == root_parts:
            return True
    return False


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='docs-lint',
        description=(
            'Check the Markdown and reST lines a change adds against the Charm Tech '
            'docs style, and fail on an error-level alert (Latin abbreviations, '
            'product names, pointer-only link text). Without --all-lines, only '
            'alerts on lines added since the merge base with the base ref are '
            'reported, so existing text never fails the check.'
        ),
    )
    parser.add_argument(
        'paths',
        nargs='*',
        metavar='PATH',
        help=(
            'Files or directories to check. Without --all-lines, only changed '
            'files under these paths are checked. With --all-lines, every '
            'Markdown and reST file named or under a directory named is '
            'checked whole, changed or not.'
        ),
    )
    parser.add_argument(
        '--base',
        metavar='REF',
        help=(
            'The ref to compare with. The default is origin/$GITHUB_BASE_REF in '
            'a pull_request workflow, and otherwise origin/HEAD, origin/main or '
            'origin/master, whichever exists first.'
        ),
    )
    parser.add_argument(
        '--all-lines',
        action='store_true',
        help=(
            'Report every alert in the files, not only those on added lines. '
            'With no PATH, the changed files are checked whole.'
        ),
    )
    parser.add_argument(
        '--warnings-only',
        action='store_true',
        help='Report error-level alerts but always exit 0, for a first pulse in a repository.',
    )
    return parser


def _select(args: argparse.Namespace) -> tuple[list[str], dict[str, set[int]] | None]:
    """Return the files to run Vale on, and the added lines to keep (None for all)."""
    if args.all_lines and args.paths:
        return _expand(args.paths), None
    # A diff names paths from the top of the work tree, so work from there,
    # and rewrite any paths given on the command line to match.
    top = _git('rev-parse', '--show-toplevel').strip()
    roots = [os.path.relpath(os.path.abspath(p), top) for p in args.paths]
    for name in args.paths:
        if not os.path.exists(name):
            raise UsageError(f'{name}: no such file or directory')
    os.chdir(top)
    base = args.base or _default_base()
    added = _changed_lines(_merge_base(base))
    if roots:
        added = {p: lines for p, lines in added.items() if _under(p, roots)}
    files = sorted(added)
    return files, (None if args.all_lines else added)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the check and print what it finds; return the exit status."""
    args = _build_parser().parse_args(argv)
    try:
        files, added = _select(args)
        if not files:
            print('docs-lint: no changed Markdown or reST files.', file=sys.stderr)
            return 0
        alerts = run_vale(files)
    except (UsageError, ValeError) as exc:
        print(f'docs-lint: {exc}', file=sys.stderr)
        return 2
    if added is None:
        kept = sorted(alerts, key=lambda a: (a.path, a.line, a.column, a.check))
    else:
        kept = keep_added(alerts, added)
    for alert in kept:
        print(format_alert(alert))
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        for alert in kept:
            print(format_annotation(alert, warnings_only=args.warnings_only))
    print(summary(kept, files=len(files), warnings_only=args.warnings_only), file=sys.stderr)
    return exit_status(kept, warnings_only=args.warnings_only)


if __name__ == '__main__':
    sys.exit(main())
