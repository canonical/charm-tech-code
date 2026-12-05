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


"""Values that are the same wherever the tool runs."""

from __future__ import annotations

# The organisation whose repositories the routing table names. Load is always
# counted here, so a trial run against a pull request on a fork still sees the
# team's real queues.
ORG = 'canonical'

# Authors whose pull requests are never routed. GitHub marks an app's account
# as type "Bot" and gives it a `[bot]` suffix, which `is_bot` also checks;
# these are the names that turn up without one.
BOT_LOGINS = frozenset({'dependabot', 'renovate', 'github-actions'})

# The routing table shipped with the package.
ROUTING_FILE = 'routing.toml'
