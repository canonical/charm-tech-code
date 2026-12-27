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


"""Running Vale with the bundled style."""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import platform
import subprocess
import sys
from collections.abc import Sequence

from vale.main import download_vale_if_missing

from ._ignore import drop_shielded
from ._report import Alert

STYLE_DIR = pathlib.Path(__file__).parent / 'styles'
# `StylesPath = .` in the file is resolved against the file's own directory,
# so the config can be used where it is installed.
CONFIG = STYLE_DIR / 'vale.ini'


# The SHA-256 of the `vale` binary in each Vale 3.13.0 release archive, by
# `sys.platform` and machine. The wheel fetches the archive from GitHub
# without checking it, so the binary is checked before it runs. Update these
# with the `vale` pin: each archive's own digest is in the release's
# checksums.txt, and the binary's digest is taken after extracting it.
VALE_SHA256 = {
    ('linux', 'x86_64'): 'ddb47535314ba22a5253a2eef8fac496ed51799a025714aff3267e6faf9d32df',
    ('linux', 'aarch64'): '3f6e44a5b876cb91a853e68538d8dd973de103506c50c9a8f2c49e0ba5be6162',
    ('darwin', 'x86_64'): 'e715f65d767f829d4d0376aa57c7586b7b1dbcd99e455f5cc6f9b1332d24e568',
    ('darwin', 'arm64'): '6275df81f425cd4202e3e51014c6f225788b480c9b2de3312ae2d9d275aab9b3',
}


class ValeError(Exception):
    """Vale could not be found or started, or it stopped with an error."""


def vale_binary() -> str:
    """Return the path of the Vale binary, fetching it first if the wheel has not yet.

    The binary is checked against `VALE_SHA256` before it is returned.
    `DOCS_LINT_VALE` names another binary instead, for a machine that has
    Vale installed already and cannot reach GitHub's release downloads, and
    that binary is used as it is.
    """
    override = os.environ.get('DOCS_LINT_VALE')
    if override:
        return override
    try:
        binary = download_vale_if_missing()
    # The wheel raises RuntimeError for a platform Vale has no binary for.
    except (OSError, RuntimeError) as exc:
        raise ValeError(f'could not fetch the Vale binary: {exc}') from exc
    _check_digest(binary)
    return binary


def _check_digest(binary: str) -> None:
    key = (sys.platform, platform.machine().lower())
    expected = VALE_SHA256.get(key)
    if expected is None:
        print(
            f'docs-lint: the Vale binary is not checked on {key[0]} {key[1]}.',
            file=sys.stderr,
        )
        return
    try:
        actual = hashlib.sha256(pathlib.Path(binary).read_bytes()).hexdigest()
    except OSError as exc:
        raise ValeError(f'could not read the Vale binary: {exc}') from exc
    if actual != expected:
        raise ValeError(
            f'the Vale binary at {binary} has SHA-256 {actual}, not the {expected} '
            'of the pinned release; delete it so that it is fetched again, or set '
            'DOCS_LINT_VALE to a Vale binary you trust.'
        )


def _environment() -> dict[str, str]:
    # Vale checks reST by running `rst2html`. docutils installs it next to
    # this interpreter, which is not necessarily on PATH under `uvx`.
    env = dict(os.environ)
    bindir = str(pathlib.Path(sys.executable).parent)
    env['PATH'] = os.pathsep.join([bindir, env.get('PATH', '')])
    return env


def parse_output(output: str) -> list[Alert]:
    """Return the alerts in the output of `vale --output=JSON`."""
    data = json.loads(output or '{}')
    if 'Code' in data and 'Text' in data:
        raise ValeError(data['Text'].strip())
    return [
        Alert(
            path=path,
            line=item['Line'],
            column=item['Span'][0],
            check=item['Check'],
            message=item['Message'],
            severity=item['Severity'],
        )
        for path, items in data.items()
        for item in items
    ]


def run_vale(paths: Sequence[str], *, cwd: str | os.PathLike[str] | None = None) -> list[Alert]:
    """Run Vale with the bundled style on `paths`, and return its alerts.

    Paths are passed to Vale as given, so an alert's path is the same string
    the caller passed in, relative to `cwd`. Alerts that a raw-scope rule
    raises in code or ignored text are left out, as the other rules never
    see that text.
    """
    if not paths:
        return []
    cmd = [vale_binary(), f'--config={CONFIG}', '--output=JSON', '--no-exit', *paths]
    try:
        result = subprocess.run(
            cmd, cwd=cwd, env=_environment(), capture_output=True, text=True, check=False
        )
    except OSError as exc:
        raise ValeError(f'could not run Vale: {exc}') from exc
    try:
        alerts = parse_output(result.stdout)
    except json.JSONDecodeError as exc:
        detail = result.stderr.strip() or result.stdout.strip()
        raise ValeError(f'Vale exited with status {result.returncode}: {detail}') from exc
    if result.returncode != 0:
        raise ValeError(f'Vale exited with status {result.returncode}: {result.stderr.strip()}')
    return drop_shielded(alerts, cwd=cwd)
