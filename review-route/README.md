# review-route

Picks who to request a pull request review from, and requests it.

The choice depends on two things: which area the pull request changes, from a routing table of repositories and paths, and how many open review requests each candidate already has. The author (or their agent) runs it once the pull request is ready for review. It uses the author's own `gh` login, so the request comes from them and there is no token to manage.

```
$ review-route canonical/operator#3007
Area: operator (412 of 431 changed lines)
Candidates: james-garner-canonical (9 open), tromai (3 open)
james-garner-canonical has more than 8 open requests, so: tromai
Requested review from tromai.
```

## What it does

1. It reads the pull request: the repository, the author, whether it's a draft, the changed files with their line counts, and who is already requested or has already reviewed.
2. Each changed file goes to the first rule for its repository whose paths match it. The pull request's area is the rule with the most changed lines, and a tie goes to the earlier rule. A pull request that is mostly code with a little documentation goes by the code.
3. The candidates are the rule's reviewers, in order, without the author or anyone who is already requested or has already reviewed.
4. A candidate's load is the number of open pull requests where they are personally requested (`user-review-requested:`) in the repositories the table lists. Team requests don't count.
5. It takes the first candidate with no more than the threshold (8) open requests. If everyone is over it, it takes the one with the fewest. A rule with `pick = "least-loaded"` always takes the one with the fewest.
6. It requests the review with `POST /repos/{owner}/{repo}/pulls/{n}/requested_reviewers`. `gh pr edit` isn't used because it fails on repositories affected by the Projects (classic) deprecation.

Every line of output says why, so a surprising choice can be argued with. Beyond that:

* `--dry-run` prints the choice and requests nobody.
* A draft gets the same output, with nothing requested. That shows whether the reviewer has room before the pull request is marked ready.
* If someone is already requested personally, nobody is added unless `--add` is given.
* A pull request opened by a bot (Dependabot, Renovate, any `[bot]` account) is reported and skipped.
* charmlibs pull requests are refused, with the reason the table gives: charmlibs has its own CODEOWNERS routing.

It only routes. Whether a pull request needs a second reviewer is still the author's call.

## Running it

```shell
uvx --from "git+https://github.com/canonical/charm-tech-code@<40-char-sha>#subdirectory=review-route" \
  review-route canonical/operator#3007
```

A pull request URL works too. `gh` must be installed and logged in as the author. Add `--dry-run` to see the choice without requesting anyone.

## Changing the routing table

The table is [`routing.toml`](src/charm_tech_code/review_route/routing.toml), inside the package, so a change to who reviews what is a pull request to this repository. It is checked when it is loaded: an unknown key, a misspelt `pick`, or a repository with no rule of its own stops the command with a message, rather than routing something oddly.

* `threshold` is the most open requests someone can have and still be picked first.
* `repos` lists the repositories that are routed and whose requests count towards load. `excluded` maps a repository to the reason it is refused.
* Each `[[rule]]` has a `repo` (a name, a list of names, or `"*"` for every repository), `paths` (globs where `**` crosses directories and `**/*.md` includes the root), and `reviewers` in order of preference.
* `pick = "least-loaded"` ignores the order and takes whoever has the fewest open requests.
* `then = "repo"` means that if nobody in the rule is at or under the threshold, the repository's own rule is used instead. The docs rule uses it.

To try a change before proposing it, run with `--config path/to/routing.toml --dry-run`.

These are choices in the current table that may want changing:

* `**/*.md` sends `AGENTS.md`, `CLAUDE.md` and changelogs to David as well as the docs. If that's wrong, exclude those files by name rather than narrowing the rule to `docs/**`.
* A pull request goes by the area with the most changed lines, so David isn't asked about a one-line README change in a code pull request. Lockfiles count as changed lines, so a docs change that also updates `uv.lock` may go to the repository's reviewers.
* `api_demo_server`, a tutorial demo, is with the tooling repositories.

## Developing

```shell
uv sync --group unit
uv run pytest
```

The tests don't use the network or `gh`: routing is a pure function, and the GitHub calls are behind a small interface that the tests replace.
