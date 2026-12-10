# review-route

Suggests who to ask to review a pull request. The author then requests the review themselves.

The choice depends on two things: which area the pull request changes (docs, or the repository's code), and how many open review requests each candidate already has. The author (or their agent) runs it once the pull request is ready for review. It reads GitHub with the author's own `gh` login, so there is no token to manage, and it changes nothing.

```
$ review-route canonical/operator#3007
Area: operator
Candidates: james-garner-canonical (9 open), tromai (3 open)
james-garner-canonical has more than 8 open requests, so: tromai
Suggested reviewer: tromai
```

## What it does

1. It reads the pull request: the repository, the author, the changed files, and who is already requested or has already reviewed (any submitted review counts, including a comment-only one).
2. If every changed file is documentation (under `docs/`, or any Markdown file), David is suggested first, unless he is the author, has already reviewed, or has more than the threshold (8) open requests.
3. Otherwise, or if David can't take it, the candidates are the repository's reviewers, in order, without the author or anyone who has already reviewed.
4. A candidate's load is the number of open pull requests where they are personally requested (`user-review-requested:`) anywhere in the canonical organisation, not only in the repositories it routes. Team requests don't count.
5. It takes the first candidate with no more than the threshold open requests. If everyone is over it, it takes the one with the fewest. In the tooling repositories, it always takes the one with the fewest, so tooling review is spread across the team.

Every line of output says why, so a surprising choice can be argued with. The last line is always `Suggested reviewer:` with a login, or `none`, unless the pull request can't be routed at all (exit status 1). Beyond that:

* If someone is already requested personally, there's no suggestion.
* A pull request opened by a bot (Dependabot, Renovate, any `[bot]` account) is reported and skipped.
* charmlibs pull requests are refused: charmlibs has its own CODEOWNERS routing.

It only suggests. Who to request, and whether a pull request needs a second reviewer, is still the author's call.

## Running it

```shell
uvx --from "git+https://github.com/canonical/charm-tech-code#subdirectory=review-route" \
  review-route canonical/operator#3007
```

Run it from `main` rather than a pinned SHA, since who reviews what is in the code. A pull request URL works too. `gh` must be installed and logged in as the author.

## Changing who reviews what

Who reviews what is in [`_table.py`](src/charm_tech_code/review_route/_table.py): the threshold, the docs reviewer, each repository's reviewers in order of preference, the repositories that take the least loaded, and the ones that are never routed. A change to it is a pull request to this repository, reviewed like any other code.

These are choices in the current table that may want changing:

* Any Markdown file counts as documentation, so `AGENTS.md`, `CLAUDE.md` and changelogs go to David too. If that's wrong, exclude them by name in `is_docs`.
* A pull request only goes to David if every file it changes is documentation, so he isn't asked about a README change in a code pull request. A docs change that also updates a lockfile goes to the repository's reviewers.
* `api_demo_server`, a tutorial demo, is with the tooling repositories.

## Developing

```shell
uv sync --group unit
uv run pytest
```

The tests don't use the network or `gh`: routing is a pure function, and the GitHub calls are behind a small interface that the tests replace.
