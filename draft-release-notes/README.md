# draft-release-notes

Drafts a release's notes with a model, for a human to edit before the release is published.

The changelog is the reference, and the `changelog` package generates it deterministically. Release notes are the explanation: what someone using the project should know about this release, and why it matters to them. A model writes the first draft, a human edits it in the release pull request's description, and that edited text becomes the body of the GitHub release.

Without an API key, or a model to use, or if the call fails, it writes a short placeholder asking the reviewer to write the notes themselves, and still exits successfully. A release is never blocked on drafting prose that a human is going to rewrite anyway.

## Running it

```shell
uvx --from "git+https://github.com/canonical/charm-tech-code@<40-char-sha>#subdirectory=draft-release-notes" \
  draft-release-notes \
    --repo "$GITHUB_REPOSITORY" --version "$VERSION" --previous "$PREVIOUS" --branch "$BRANCH" \
    --changelog changes-entry.md --exemplars exemplars.md \
    --compare-url "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/compare/$PREVIOUS...$VERSION" \
    --commits commits.txt --docs-url https://canonical.com/juju/docs/ops/latest \
    --output release-notes.md --title-output release-title.md \
    --second-output second-draft.md
```

`--changelog` is this release's entry, as `changelog changes-entry` prints it. `--title-output` is optional: where to write a one-line summary for the release's title, the part after `X.Y.Z: `, which the model gives as a `Title:` line ahead of the notes. Like the notes, it is always written, as a placeholder when there is no model or the model did not suggest one. `--exemplars` is optional: the bodies of a few past releases whose notes are worth writing like, which is the only thing a repository chooses for itself. The key and the model come from the environment, as `OPENROUTER_API_KEY` and `OPENROUTER_MODEL`.

`--commits` is optional, and makes a large difference to the draft: the range's commit messages, which under squash merging are the pull-request descriptions. The changelog says what changed in a line; the descriptions say what it means, often with an example the notes can use. Write the file with:

```shell
git log --reverse --no-merges --name-only --format='%x1e%s%x1f%b%x1f' "$PREVIOUS..$BRANCH" > commits.txt
```

The commits the changelog leaves out (`chore`, and a security advisory's merge) are dropped, `ci` and `test` commits keep only their subject and files, and trailers go. With `--docs-url`, a page under `--docs-dir` (`docs` unless you say otherwise) that a commit changed is passed to the model with its published address, so that a new how-to is linked rather than left as a question for the reviewer. `docs/howto/brew.md` is taken to be published at `<docs-url>/howto/brew/`, which is how sites built with the Canonical Sphinx Stack serve pages. Run it from the root of the checkout, on the branch being released: a page whose file isn't there was moved or removed in the release, so its address isn't given.

`--public-api` is optional too: a text file of what the package exports at this release, such as each public module's `__all__`, which the model treats as fact. Commit messages often name a class by the module it was written in rather than where a charm imports it from, and without this the model can only guess or ask. For `ops`, a script like this writes it:

```python
import ops, ops.pebble, ops.testing

for module in (ops, ops.pebble, ops.testing):
    # ops.pebble has no __all__, so fall back to the names whose
    # __module__ is this module.
    names = getattr(module, '__all__', None) or [
        n
        for n in dir(module)
        if not n.startswith('_')
        and getattr(getattr(module, n), '__module__', None) == module.__name__
    ]
    print(f'{module.__name__}: {", ".join(sorted(names))}')
```

Run the script where the package's extras are installed, against the branch being released.

`--facts` is optional, and is for anything else the model should treat as true at this release: a text file, usually put together from the reference documentation. The commit messages don't always say what a new lint rule checks for, or what an exit code means, and without the answer the draft leaves an "Unsure:" note for the reviewer. Give only what the release touches, with the address of each page, so that the notes can link it. For a `charmlint` release with a new rule, it might be:

```markdown
## Exit codes

Page: https://canonical.com/juju/docs/charmlint/reference/cli/#exit-codes

0 means that no errors were found. With `--strict`, it means no errors or warnings.

## Rules

### FEATURES-009 (no-assumes-k8s-api)

Page: https://canonical.com/juju/docs/charmlint/reference/rules/#features-009-no-assumes-k8s-api

A warning. Flag a Kubernetes charm that does not declare `assumes: k8s-api`.
```

`canonical/charmlint`'s `.github/release/release-facts.py` writes one from its documentation.

`--second-output` is optional: where to write a second draft, from the same prompt and the same model, asked for at the same time as the first so that the run takes about as long as it would for one (although it costs twice as much). With one draft, there's no telling whether something in it comes from the prompt or from how that draft happened to come out; something in both drafts probably comes from the prompt. It is written as a collapsed `<details>` block, to go in the release pull request's description below the notes and outside the markers, so that it reaches the reviewer and nobody else. It is only ever for comparison: it never stands in for the notes, even when the first draft fails, and when it fails or comes back empty the file is written empty, so the block disappears rather than asking for anything.

`canonical/operator`'s `.github/workflows/propose-release.yaml` is the calling side, including how it fetches the exemplars and wraps the notes and the summary in the `release-notes` and `release-title` markers that the `changelog` package's `release-body` and `release-title` read them back out of.

## The prompt

`src/charm_tech_code/draft_release_notes/prompt.md` is the Charm Tech release-notes prompt. Release notes across our repositories should read the same way, so every repository that uses this gets the same prompt: edit it when the drafts come out wrong, but not to suit one repository. `<repo>` and `<version>` are filled in when it is sent.

The model reads every character of the file, so notes for the people editing it belong here rather than in it.

## Developing

```shell
uv sync --group unit
uv run pytest
```
