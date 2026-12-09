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

"""Shared helpers for charm-tech-baseline skill checks and fixes.

Imported by every check / fix script. No side effects on import.
"""

from __future__ import annotations

import contextlib
import functools
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Generator, Iterable
from pathlib import Path
from typing import Any

# Templates and question batteries ship with the package rather than sitting
# beside the skill, so a `uvx --from git+...` invocation carries them too.
ASSETS = Path(__file__).parent / 'assets'


# Exit codes. Every check script exits with one of these.
EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_NA = 2
EXIT_UNKNOWN = 3


def repo_root() -> Path:
    """Return the repo root.

    Falls back to CWD when not inside a git tree (the skill can be invoked
    against an unpacked tarball, for example).
    """
    try:
        out = subprocess.run(
            # ruff: ignore[start-process-with-partial-path]
            ['git', 'rev-parse', '--show-toplevel'],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if out:
            return Path(out)
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    return Path.cwd()


def origin_url() -> str:
    """Return the origin remote URL normalised to https form, without a trailing .git.

    Empty string if no origin remote.
    """
    return remote_url('origin')


def remote_url(remote: str) -> str:
    """Return a remote's URL normalised to https form, without a trailing .git.

    Empty string if there is no such remote.
    """
    try:
        url = subprocess.run(
            # ruff: ignore[start-process-with-partial-path]
            ['git', 'config', '--get', f'remote.{remote}.url'],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ''
    if url.startswith('git@github.com:'):
        url = 'https://github.com/' + url[len('git@github.com:') :]
    if url.endswith('.git'):
        url = url[:-4]
    return url


@functools.cache
def baseline_slug() -> str:
    """Return the owner/repo whose baseline applies to the repo in the CWD.

    That is the origin remote's, unless origin is a fork of a canonical/*
    repo: Charm Tech engineers routinely work from a personal fork, and the
    tier, the settings and the releases that matter are the upstream's, not
    the fork owner's. The fork is found through `gh repo view --json
    isFork,parent`, or failing that an `upstream` remote under canonical/.

    Empty string when origin is absent or is not a GitHub URL.
    """
    slug = _github_slug(origin_url())
    if not slug or slug.startswith('canonical/'):
        return slug
    if shutil.which('gh'):
        parent = run([
            'gh',
            'repo',
            'view',
            slug,
            '--json',
            'isFork,parent',
            '--jq',
            r'select(.isFork) | .parent'
            r' | select(.owner.login == "canonical")'
            r' | "\(.owner.login)/\(.name)"',
        ]).stdout.strip()
        if parent:
            return parent
    upstream = _github_slug(remote_url('upstream'))
    if upstream.startswith('canonical/'):
        return upstream
    return slug


def _github_slug(url: str) -> str:
    """Return owner/repo from a normalised GitHub URL, or '' if it is not one."""
    prefix = 'https://github.com/'
    if not url.startswith(prefix):
        return ''
    parts = url[len(prefix) :].strip('/').split('/')
    if len(parts) != 2 or not all(parts):
        return ''
    return '/'.join(parts)


_collector: list[dict[str, Any]] | None = None


@contextlib.contextmanager
def collecting() -> Generator[list[dict[str, Any]], None, None]:
    """Capture what emit_check produces instead of printing it.

    Nesting is not supported, and does not happen: only the umbrella runner
    collects, and a check never runs another check.
    """
    global _collector
    results: list[dict[str, Any]] = []
    _collector = results
    try:
        yield results
    finally:
        _collector = None


def emit_check(
    check_id: str,
    status: str,
    summary: str,
    evidence: dict[str, Any] | None = None,
    remediation: dict[str, Any] | None = None,
) -> None:
    """Emit a single check result as a JSON object on one line to stdout.

    status is one of: pass, fail, na, unknown.
    """
    payload = {
        'id': check_id,
        'status': status,
        'summary': summary,
        'evidence': evidence if evidence is not None else {},
        'remediation': remediation,
    }
    if _collector is not None:
        # The umbrella runner imports each check and calls its main() in
        # process, so the result is handed over directly rather than being
        # printed and reparsed.
        _collector.append(payload)
        return
    # Single-line JSON, for a check invoked on its own.
    sys.stdout.write(json.dumps(payload, separators=(',', ':')))
    sys.stdout.write('\n')


def tier_applies(check_tiers: str | Iterable[str], current_tier: str) -> bool:
    """True when the current tier is in the check's applicable tiers.

    check_tiers may be a comma-separated string ("product,canonical") or
    any iterable of strings.
    """
    if isinstance(check_tiers, str):
        tiers = {t.strip() for t in check_tiers.split(',') if t.strip()}
    else:
        tiers = set(check_tiers)
    return current_tier in tiers


def parse_tier(argv: list[str] | None = None) -> str:
    """Extract --tier=<value> from argv. Returns empty string if absent.

    Unknown flags are ignored (each check only cares about --tier).
    """
    args = argv if argv is not None else sys.argv[1:]
    for arg in args:
        if arg.startswith('--tier='):
            return arg[len('--tier=') :]
    return ''


def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    """Run a command with text=True and capture_output=True by default.

    A convenience wrapper around subprocess.run. Never raises on non-zero
    exit — callers should inspect .returncode.
    """
    kwargs.setdefault('text', True)
    kwargs.setdefault('capture_output', True)
    kwargs.setdefault('check', False)
    return subprocess.run(cmd, **kwargs)


class RepoRootUnreachableError(Exception):
    """The repo root exists according to git but can't be changed into."""


def cd_repo_root() -> Path:
    """Chdir to the repo root and return it.

    Raises RepoRootUnreachableError if the root can't be reached. When these were
    standalone scripts this was `sys.exit(3)`, but every check and fix now
    runs inside the one process, where an exit would end the whole run and
    lose every result collected so far. The runner turns the exception into
    a note, and `fix` into exit code 3.

    The chdir is process-wide, and the checks rely on that being harmless:
    they all chdir to this same root, so the order they run in doesn't
    matter. A check that chdirs anywhere else must change back.
    """
    root = repo_root()
    try:
        os.chdir(root)
    except OSError as exc:
        raise RepoRootUnreachableError(f'cannot change into the repo root {root}: {exc}') from exc
    return root
