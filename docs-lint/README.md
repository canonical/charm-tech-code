# docs-lint

Checks the Markdown and reST lines a pull request adds against the Charm Tech docs style, so that the mechanical part of docs review is done before anyone is asked to review.

The style is ten Vale rules in [`styles/CharmTech`](src/charm_tech_code/docs_lint/styles/CharmTech), run by Vale 3.13.0 (the PyPI wheel, at the version the documentation starter pack pins). Three rules are at error level and fail the check:

* `CharmTech.Latin`: Latin abbreviations, including `via`.
* `CharmTech.ProductNames`: product names in prose, such as Juju, Charmcraft, GitHub and Pebble, written with the wrong capitalisation.
* `CharmTech.LinkText`: link text that only points, such as `here` or `this branch`.

The other seven are warnings or, for `simply` and `easily`, a suggestion, which are printed but never fail the check: dashes joining clauses, `Note that`, bare `ops` in prose, US spellings, `For more information, see`, `simply` and `easily`, and curly quotes. Each rule file says where the rule comes from in its comments.

Only alerts on lines the change adds are reported. A page that already has a `via` in it doesn't fail a pull request that fixes a typo two lines down, so a repository doesn't need to clean up its existing docs before turning the check on.

## Running it

```shell
uvx --from "git+https://github.com/canonical/charm-tech-code@<40-char-sha>#subdirectory=docs-lint" docs-lint
```

With no arguments, it finds the merge base of `HEAD` and the base branch, takes the diff from there to the working tree (so uncommitted edits count, and so do new files git doesn't yet track), runs Vale on the changed `*.md` and `*.rst` files, and keeps the alerts on added lines. In a `pull_request` workflow the base branch is `origin/$GITHUB_BASE_REF`. Anywhere else it is `origin/HEAD`, `origin/main` or `origin/master`, whichever exists first, and `--base REF` names another.

Each alert is printed as `path:line: [Rule] message`, and a count goes to stderr. The exit status is 1 when an error-level alert is kept, 2 when git or Vale can't run, and 0 otherwise. In GitHub Actions, the alerts are also printed as annotations, so they show on the lines in the pull request's diff.

The other options:

* `--warnings-only` prints the same alerts but always exits 0. Use it for the first pulse in a repository, then take it out.
* `--all-lines PATH ...` checks the named files, or every Markdown and reST file under the named directories, whole, whether they changed or not. This is for an author or an agent working on a page, or for seeing what a whole docs tree would report. Directories starting with a dot, `_build`, `_dev`, `node_modules` and `venv` are skipped.
* `PATH ...` without `--all-lines` limits the diff to changed files under those paths.

The first run fetches the Vale binary from Vale's GitHub releases. That is how the `vale` wheel works, and the binary is kept in uv's cache after that. Before it runs, docs-lint checks the binary's SHA-256 against the pinned release, on Linux and macOS for amd64 and arm64, and stops with exit status 2 if it doesn't match. Set `DOCS_LINT_VALE` to the path of another Vale binary to use that one instead.

## Writing about a banned word

A page about the style, or about a command, sometimes has to name a word the rules ban. Put the word in code format (`` `via` ``), which Vale doesn't check, or use the starter pack's role: `` {vale-ignore}`via` `` in MyST Markdown, or `` :vale-ignore:`via` `` in reST. The check says so when it fails.

Vale treats a backtick fence as code, so text in a ```` ```{note} ```` admonition isn't checked. A `:::{note}` admonition is.

## In CI

One job per repository, on every pull request (with no `paths:` filter, so it can be a required check; it exits straight away when no docs changed):

```yaml
name: Docs lint

on:
  pull_request:

permissions:
  contents: read

jobs:
  docs-lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          # The merge base with the base branch needs the history.
          fetch-depth: 0
          persist-credentials: false
      - uses: astral-sh/setup-uv@1db35dd8eee11c5894872e0b383ae6c406cf738d  # v10.4.0
      # Warnings only for the first pulse. Then remove the flag, so that the
      # three error-level rules fail the job.
      - run: uvx --from "git+https://github.com/canonical/charm-tech-code@<40-char-sha>#subdirectory=docs-lint" docs-lint --warnings-only docs
```

Name the directories that hold your docs. Without a path, it checks every changed Markdown and reST file, including generated ones such as `CHANGES.md` and agent instructions such as `AGENTS.md`.

GitHub shows only the first 10 error and 10 warning annotations from a step inline, so on a large change, the job log has the full list.

## For an author's agent

Each repository's `AGENTS.md` should gain this line, with the same SHA as the workflow:

```markdown
Before asking for review on a change to Markdown or reST docs, run `uvx --from "git+https://github.com/canonical/charm-tech-code@<40-char-sha>#subdirectory=docs-lint" docs-lint` and fix what it reports on the lines you added.
```

## Scope

Markdown and reST only. Docstrings and comments in code aren't checked. The style runs on its own, not alongside the starter pack's Canonical style, so `make vale` and `make spelling` still do their own jobs.

## Developing

```shell
uv sync --group unit
uv run pytest
```

The style tests run the real Vale on short snippets, one that each rule should flag and one it should leave alone. Without network access they are skipped when the Vale binary hasn't been fetched yet, except in CI, where they fail.
