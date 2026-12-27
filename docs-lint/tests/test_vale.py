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

import hashlib
import pathlib

import pytest

from charm_tech_code.docs_lint import _vale


@pytest.fixture
def fake_binary(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> pathlib.Path:
    binary = tmp_path / 'vale_bin'
    binary.write_bytes(b'not really vale')
    monkeypatch.delenv('DOCS_LINT_VALE', raising=False)
    monkeypatch.setattr(_vale, 'download_vale_if_missing', lambda: str(binary))
    monkeypatch.setattr(_vale.sys, 'platform', 'linux')
    monkeypatch.setattr(_vale.platform, 'machine', lambda: 'x86_64')
    return binary


def test_a_binary_with_the_expected_digest_is_used(
    fake_binary: pathlib.Path, monkeypatch: pytest.MonkeyPatch
):
    digest = hashlib.sha256(fake_binary.read_bytes()).hexdigest()
    monkeypatch.setitem(_vale.VALE_SHA256, ('linux', 'x86_64'), digest)
    assert _vale.vale_binary() == str(fake_binary)


def test_a_binary_with_another_digest_is_refused(fake_binary: pathlib.Path):
    with pytest.raises(_vale.ValeError, match='SHA-256'):
        _vale.vale_binary()


def test_a_platform_without_a_digest_runs_unchecked(
    fake_binary: pathlib.Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(_vale.platform, 'machine', lambda: 'riscv64')
    assert _vale.vale_binary() == str(fake_binary)
    assert 'not checked' in capsys.readouterr().err


def test_docs_lint_vale_is_trusted(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv('DOCS_LINT_VALE', str(tmp_path / 'vale'))
    assert _vale.vale_binary() == str(tmp_path / 'vale')
