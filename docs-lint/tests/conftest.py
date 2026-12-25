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


"""Fixtures for the tests that run the real Vale.

The `vale` wheel fetches the Vale binary from Vale's GitHub releases the
first time it runs, and keeps it inside the installed package after that.
Those tests are skipped, with the reason, when the binary isn't there and
can't be fetched, so the rest of the suite still runs offline. In CI
(`CI` set), they fail instead: a skipped style test there would hide a
broken rule.
"""

from __future__ import annotations

import os

import pytest

from charm_tech_code.docs_lint import _vale


@pytest.fixture(scope='session')
def vale_binary() -> str:
    try:
        return _vale.vale_binary()
    except _vale.ValeError as exc:
        if os.environ.get('CI'):
            raise
        pytest.skip(f'no Vale binary: {exc}')
