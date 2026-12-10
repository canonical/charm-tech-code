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


"""Who reviews what. A change here is a pull request, reviewed like any other code."""

from __future__ import annotations

ORG = 'canonical'

# The most open review requests someone can have and still be asked first.
THRESHOLD = 8

# Docs go to David first, in every repository, then to the repository's own
# reviewers if he is the author, already asked, or over the threshold.
DOCS_REVIEWER = 'dwilding'

# Each routed repository's reviewers, in order of preference.
_TOOLING = ('james-garner-canonical', 'tromai', 'benhoyt', 'dwilding', 'tonyandrewmeyer')
REVIEWERS: dict[str, tuple[str, ...]] = {
    'operator': ('james-garner-canonical', 'tromai'),
    'pebble': ('hpidcock', 'MattPatchava'),
    'concierge': ('hpidcock', 'MattPatchava'),
    'jubilant': ('tromai', 'benhoyt'),
    'pytest-jubilant': ('tromai', 'benhoyt'),
    'charm-tech': ('benhoyt',),
    'charm-tech-code': _TOOLING,
    'charmlint': _TOOLING,
    'hyrum': _TOOLING,
    'charmhub-listing-review': _TOOLING,
    'charm-ubuntu': _TOOLING,
    'api_demo_server': _TOOLING,
}

# Repositories where the order doesn't matter: whoever has the fewest open
# requests is asked, so tooling review is spread across the team.
LEAST_LOADED = frozenset({
    'charm-tech-code',
    'charmlint',
    'hyrum',
    'charmhub-listing-review',
    'charm-ubuntu',
    'api_demo_server',
})

# Repositories that are never routed, and why.
EXCLUDED = {'charmlibs': 'charmlibs has its own CODEOWNERS routing.'}

# Authors whose pull requests are never routed. Bot accounts come back from
# REST as type "Bot" with a `[bot]` suffix, which `is_bot` checks. These names
# are a backstop.
BOT_LOGINS = frozenset({'dependabot', 'renovate', 'github-actions'})


def is_docs(path: str) -> bool:
    """Whether a changed file counts as documentation.

    Any Markdown file counts, so `AGENTS.md`, `CLAUDE.md` and changelogs do
    too. If that's wrong, exclude them by name here.
    """
    return path.startswith('docs/') or path.endswith('.md')
