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

import json
import os
import pathlib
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


class ValeError(Exception):
    """Vale could not be found or started, or it stopped with an error."""


def vale_binary() -> str:
    """Return the path of the Vale binary, fetching it first if the wheel has not yet.

    `DOCS_LINT_VALE` names another binary instead, for a machine that has
    Vale installed already and cannot reach GitHub's release downloads.
    """
    override = os.environ.get('DOCS_LINT_VALE')
    if override:
        return override
    try:
        return download_vale_if_missing()
    # The wheel raises RuntimeError for a platform Vale has no binary for.
    except (OSError, RuntimeError) as exc:
        raise ValeError(f'could not fetch the Vale binary: {exc}') from exc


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
