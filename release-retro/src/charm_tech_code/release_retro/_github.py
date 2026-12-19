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
"""Reading from GitHub, through the `gh` CLI.

`gh` handles the authentication, both on a runner (`GH_TOKEN`) and on a
laptop, so this module only has to build the calls.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any


def api(path: str, *, paginate: bool = False) -> Any:
    """Return the decoded JSON from a REST call.

    With `paginate`, the pages are joined: lists are concatenated, and for a
    response that wraps its list in an object (such as `jobs` or
    `workflow_runs`), the lists inside are.
    """
    if not paginate:
        return json.loads(_run(['gh', 'api', path]))
    # `--paginate` prints each page as its own JSON document, one after the
    # other. (`--slurp` would join them, but older `gh` releases lack it.)
    data = _documents(_run(['gh', 'api', '--paginate', path]))
    if all(isinstance(page, list) for page in data):
        return [item for page in data for item in page]
    merged: dict[str, Any] = {}
    for page in data:
        for key, value in page.items():
            if isinstance(value, list):
                merged.setdefault(key, []).extend(value)
            else:
                merged[key] = value
    return merged


def _documents(output: str) -> list[Any]:
    """Split output made of JSON documents written one after another."""
    decoder = json.JSONDecoder()
    documents: list[Any] = []
    index = 0
    while True:
        while index < len(output) and output[index].isspace():
            index += 1
        if index == len(output):
            return documents
        document, index = decoder.raw_decode(output, index)
        documents.append(document)


def graphql(query: str, **variables: str | int) -> Any:
    """Return the `data` of a GraphQL query."""
    args = ['gh', 'api', 'graphql', '-f', f'query={query}']
    for name, value in variables.items():
        # -F types an int as an int; -f would send it as a string.
        args += ['-F' if isinstance(value, int) else '-f', f'{name}={value}']
    return json.loads(_run(args))['data']


def text(path: str) -> str:
    """Return the body of a REST call that isn't JSON, such as a job's log.

    Newer `gh` releases refuse to print a body that has terminal escape codes,
    which job logs do, unless they're told to. Older ones don't have the flag.
    """
    flag = '--allow-escape-sequences'
    try:
        return _run(['gh', 'api', path, flag])
    except RuntimeError as error:
        if f'unknown flag: {flag}' not in str(error):
            raise
    return _run(['gh', 'api', path])


def _run(args: list[str]) -> str:
    # The arguments are a fixed `gh` command and values from our own
    # callers, never a shell string.
    result = subprocess.run(args, capture_output=True, text=True, check=False)
    if result.returncode:
        raise RuntimeError(f'{" ".join(args[:3])} failed: {result.stderr.strip()}')
    return result.stdout
