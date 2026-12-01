# ai-failure-notifier

Reports a failed scheduled workflow run as a GitHub issue, and then enriches that issue from the run's logs.

When a scheduled workflow fails, `notify` opens an issue with a generic title and a link to the failing run, or comments on the open issue for the same workflow. `enrich` then picks that placeholder up, reads the failing run's job logs, reduces them to a deterministic failure signature, searches for issues that look like the same failure, and then either comments on the existing one or rewrites the placeholder with a real title, body and labels.

Without an API key `enrich` falls back to a plain notification. That is deliberate: the notification has to work when everything else is broken, so `notify` uses no API key and no model, and nothing `enrich` does is allowed to be a hard dependency of it.

## Running it

The tool has two subcommands. Run each from its own job, so that only the `enrich` job has the API key:

```shell
uvx --from "git+https://github.com/canonical/charm-tech-code@<40-char-sha>#subdirectory=ai-failure-notifier" ai-failure-notifier notify
uvx --from "git+https://github.com/canonical/charm-tech-code@<40-char-sha>#subdirectory=ai-failure-notifier" ai-failure-notifier enrich
```

`notify` opens an issue for the failed run, or comments on the open issue for the same workflow. It sets the `issue` and `origin` step outputs. `enrich` rewrites what `notify` posted.

Both subcommands read their inputs from the environment: `GH_TOKEN`, `REPO`, `RUN_ID`, `WORKFLOW_NAME`, and `RUN_URL`. `enrich` also needs `NOTIFY_ISSUE`, set from the `issue` output of `notify`. It optionally reads `NOTIFY_ORIGIN`, set from the `origin` output, and `OPENROUTER_API_KEY` and `OPENROUTER_MODEL`. See `canonical/jubilant`'s `.github/workflows/notify-scheduled-failure.yaml` for the calling side, including the environment mechanics the key depends on.

The request lists `deepseek/deepseek-chat` and then `deepseek/deepseek-v3.2`, with `OPENROUTER_MODEL` ahead of both if it is set, so OpenRouter moves down the list when a model errors or is rate-limited, and an enriched issue or comment records the model that answered in a hidden `<!-- ai-failure-notifications:model ... -->` comment. A rate limit, a 5xx, a timeout or a dropped connection is retried twice, waiting at most a minute in total, before the tool falls back to the plain notification.

## Developing

```shell
uv sync --group unit
uv run pytest
```
