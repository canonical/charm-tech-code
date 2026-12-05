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


"""The pull request, as much of it as routing needs."""

from __future__ import annotations

import dataclasses

from ._constants import BOT_LOGINS


@dataclasses.dataclass(frozen=True)
class ChangedFile:
    """One file a pull request changes, with its added plus deleted lines."""

    path: str
    lines: int


@dataclasses.dataclass(frozen=True)
class PullRequest:
    """A pull request, reduced to what routing reads.

    `requested` holds only people asked personally. A team request is kept
    apart in `requested_teams`, because it neither counts towards anyone's
    load nor stops a person being chosen.
    """

    owner: str
    repo: str
    number: int
    author: str
    draft: bool = False
    is_open: bool = True
    author_is_bot: bool = False
    files: tuple[ChangedFile, ...] = ()
    requested: tuple[str, ...] = ()
    requested_teams: tuple[str, ...] = ()
    reviewed: tuple[str, ...] = ()

    @property
    def ref(self) -> str:
        """The pull request as `owner/repo#number`."""
        return f'{self.owner}/{self.repo}#{self.number}'


def is_bot(login: str, *, account_type: str | None = None) -> bool:
    """Whether a login belongs to a bot rather than a person."""
    return account_type == 'Bot' or login.endswith('[bot]') or login in BOT_LOGINS
