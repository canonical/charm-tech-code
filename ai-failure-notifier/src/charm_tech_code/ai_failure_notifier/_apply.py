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


"""Writing the decision back to GitHub, and the no-LLM fallback."""

from __future__ import annotations

from typing import Any

from . import _github, _summary


def workflow_footer(workflow_name: str) -> str:
    """The `Workflow: <name>` line that every issue body and enriched comment carries.

    The notifier finds the open issue for a workflow by looking for this exact
    line, so it is built here, once, for both sides.
    """
    return f'Workflow: {workflow_name}'


def plain_fallback_title(workflow_name: str) -> str:
    """Render the generic title used for an issue opened without enrichment."""
    return f"Scheduled workflow '{workflow_name}' failed"


def plain_fallback_body(workflow_name: str) -> str:
    """Render the generic body used whenever enrichment is unavailable.

    There's no run link here because `render_body` adds one to every body.
    """
    return f"Scheduled workflow '{workflow_name}' failed."


def render_body(body: str, workflow_name: str, run_url: str, marker: str) -> str:
    """Assemble an issue or comment body, footer, run link and marker included.

    The `Workflow: <name>` footer is what keeps the notifier's coarse search
    working after enrichment has rewritten the title and body: the search
    matches on the workflow name, and without the footer it would depend on
    the model happening to leave the name in the title.

    The `Run: <url>` line is added here, as a required argument, so that every
    body links to the failing run. That includes an enriched issue, which is
    edited over the notifier's placeholder (whose only content is the run
    link). The model rarely includes a run link on its own, and adding it here
    rather than asking for it in the prompt means it is always the URL this run
    was invoked with.
    """
    return f'{body.rstrip()}\n\n{workflow_footer(workflow_name)}\nRun: {run_url}\n\n{marker}'


def apply_entry(
    repo: str,
    entry: dict[str, Any],
    marker: str,
    workflow_name: str,
    run_url: str,
    *,
    default_target: int | None = None,
) -> str:
    """Create or comment on an issue per one envelope entry, stamping `marker`."""
    body = render_body(entry['body'], workflow_name, run_url, marker)
    if entry['action'] == 'new':
        # The repo's label set is centrally managed, so anything the model
        # asked for that doesn't exist is dropped rather than created.
        labels = _github.filter_labels(entry.get('labels') or [], _github.existing_labels(repo))
        dropped = set(entry.get('labels') or []) - set(labels)
        if dropped:
            _summary.write_step_summary(
                f'Dropped labels that do not exist in this repo: {", ".join(sorted(dropped))}.'
            )
        args = ['issue', 'create', '--repo', repo, '--title', entry['title'], '--body', body]
        for label in labels:
            args += ['--label', label]
        # Resolved before the issue is created, never retried after it: a
        # failed `gh issue create --type` has already created the issue, so a
        # second attempt without the type is a duplicate rather than a repair.
        wanted_type = entry.get('issue_type')
        issue_type = (
            _github.match_issue_type(wanted_type, _github.existing_issue_types(repo))
            if wanted_type
            else None
        )
        if wanted_type and not issue_type:
            _summary.write_step_summary(
                f'Dropped issue type "{wanted_type}", which this repo does not have.'
            )
        if issue_type:
            args += ['--type', issue_type]
        return _github.gh(*args).stdout.strip()
    else:
        target = entry.get('target_issue', default_target)
        _github.gh('issue', 'comment', str(target), '--repo', repo, '--body', body)
        return f'commented on #{target}'
