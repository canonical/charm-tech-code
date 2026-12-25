# release-retro

Reports what people changed in a release pull request, so that the release tooling can be tuned from it.

The release workflows draft a changelog entry, a title and release notes, and open a pull request for people to fix them up. What they fix is the best evidence there is for what the tooling should do differently next time. The report puts it in one place:

* the title and notes as the model drafted them, against the notes as merged, paragraph by paragraph
* the changelog lines that were edited, sorted into backticks, type prefixes, rewording, moves, cuts and additions
* what people said in comments and reviews (suggested edits with nothing else said are counted, since their edits are already in the comparisons)
* the checks that failed on the release branch, including attempts that passed when retried, with the tests pytest names and any open issue that mentions them

```shell
uvx --from "git+https://github.com/canonical/charm-tech-code@<40-char-sha>#subdirectory=release-retro" \
    release-retro --repo canonical/operator --pr 3098 --output retro.md
```

It reads GitHub through the `gh` CLI, so `gh` has to be logged in, or `GH_TOKEN` set. Everything it reads is public.

`--history-since YYYY-MM-DD` also counts how often each failed test has failed on any branch since that date, which tells a test that fails once a month from one that fails every other day. It also lists up to ten tests that didn't fail on the release branch but have failed on more than one other branch, since those are probably flaky, or broken on the default branch, whether or not the release happened to hit them. It reads the log of every failed job in that time, so it is slow: about 13 minutes for two weeks of `canonical/operator`.

The draft is the pull request description as the workflow first wrote it, read from the description's edit history. If the description was never edited, the draft and the final notes are the same.
