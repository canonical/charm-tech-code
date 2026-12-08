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


"""The `notify` subcommand: make sure a failed run has an issue, before enrichment.

This runs in its own job, with no API key and no LLM, so that once it has run a
notification exists whatever happens to `enrich` afterwards.
"""

from __future__ import annotations

import os
from typing import Any

from . import _github, _summary
from ._apply import plain_fallback_body, plain_fallback_title, render_body, workflow_footer
from ._markers import Origin, render_notifier_marker

# `gh` reports the author of an issue opened with the workflow's token as
# `app/github-actions`, and of a comment posted with it as `github-actions`.
NOTIFIER_LOGINS = frozenset({'app/github-actions', 'github-actions'})


def _by_notifier(item: dict[str, Any]) -> bool:
    return item['author']['login'] in NOTIFIER_LOGINS


def find_existing_issue(issues: list[dict[str, Any]], footer: str) -> int | None:
    """The first of `issues` with `footer` as a whole line written by the workflow's token.

    The footer only counts in a body or comment the notifier or enricher wrote,
    because anyone can open an issue, or comment on one, with a line that
    matches. Without that check, they could have every later failure of the
    workflow reported on their issue instead.

    An enricher comment on someone else's issue still counts, since that is
    where it routed a real failure. Steering the model into such a comment is
    the remaining way to redirect later failures, and was judged worth that.
    """
    for issue in issues:
        texts = [issue['body']] if _by_notifier(issue) else []
        texts.extend(comment['body'] for comment in issue['comments'] if _by_notifier(comment))
        if any(footer in text.splitlines() for text in texts):
            return issue['number']
    return None


def notify(repo: str, run_id: str, workflow_name: str, run_url: str) -> tuple[int, Origin]:
    """Comment on the open issue for `workflow_name`, or open one if there isn't one.

    Returns the issue number and which of the two it did, for `enrich`.
    """
    footer = workflow_footer(workflow_name)
    try:
        existing = find_existing_issue(_github.search_open_issues(repo, footer), footer)
    except Exception as exc:  # API rejection, rate limit, transient 5xx, odd output.
        # A duplicate issue is better than no issue at all.
        _summary.write_step_summary(f'Issue search failed ({exc}); opening a new issue.')
        existing = None

    if existing is not None:
        body = (
            f"Scheduled workflow '{workflow_name}' failed again: {run_url}\n\n"
            f'{render_notifier_marker(run_id, "comment")}'
        )
        _github.gh('issue', 'comment', str(existing), '--repo', repo, '--body', body)
        return existing, 'comment'

    body = render_body(
        plain_fallback_body(workflow_name),
        workflow_name,
        run_url,
        render_notifier_marker(run_id, 'new'),
    )
    result = _github.gh(
        'issue',
        'create',
        '--repo',
        repo,
        '--title',
        plain_fallback_title(workflow_name),
        '--body',
        body,
    )
    # `gh issue create` prints the new issue's URL, ending in its number.
    return int(result.stdout.strip().rsplit('/', 1)[-1]), 'new'


def _write_outputs(path: str, outputs: dict[str, str]) -> None:
    """Set the step's outputs, which is how the `enrich` job learns the issue."""
    lines = ''.join(f'{name}={value}\n' for name, value in outputs.items())
    with open(path, 'a', encoding='utf-8') as f:
        f.write(lines)


def main() -> int:
    """Run `notify` with its inputs from the environment, and set the step outputs."""
    # Read this first, so that a job without it fails before touching any issue.
    output_path = os.environ['GITHUB_OUTPUT']
    issue, origin = notify(
        repo=os.environ['REPO'],
        run_id=os.environ['RUN_ID'],
        workflow_name=os.environ['WORKFLOW_NAME'],
        run_url=os.environ['RUN_URL'],
    )
    _write_outputs(output_path, {'issue': str(issue), 'origin': origin})
    return 0
