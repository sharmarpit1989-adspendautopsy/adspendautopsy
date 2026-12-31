# Ad Spend Autopsy swarm

Two jobs, run on Claude Managed Agents:

| Command | Who does it | What you get in `out/` |
|---|---|---|
| `grow` | Growth lead, with Demand scouts and a Content writer | `kit.md` (prospects with replies to paste, posts, DM message) and `article.md` |
| `teardown` | Teardown analyst, with no internet access | `report.md` for the client and `call-notes.md` for you |

A separate reviewer checks each result against `rubrics/` and sends it back up to three times. The agents cannot post, message or charge anyone: you review and send. They do not guarantee income.

## Setup

1. Install: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` (in `swarm/`), and the [`ant` CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart), 2.18.0 or later.
2. Sign in: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`
3. Create the agents, from `swarm/`: `ant apply agents environments`. Commit the `claude-lock.json` it writes. Run it again after editing an agent.
4. `mkdir -p private && cp business.example.md private/business.md && cp pipeline.example.csv private/pipeline.csv`, then fill in every `TODO`. You need a payment link, for example a Stripe Payment Link.

## Every week

```sh
.venv/bin/python swarm.py grow --focus "Shopify stores"
```

Post what you like, then add a row to `private/pipeline.csv` for each source. The next run reads it and favours what led to paid teardowns.

## When someone pays

```sh
.venv/bin/python swarm.py teardown search-terms.csv campaigns.csv --context notes.md --client-agreed
```

The site promises that the free tools upload nothing. This does upload, so tell the client first. Check the figures listed in `call-notes.md` before you send the report.

## Cost and data

- Each run has a spending cap: $10 for `grow`, $5 for `teardown`. Change it with `--budget`.
- Dynamic workflows are on for the Growth lead, for weeks with many communities to cover. They use extra tokens; set `workflows: {type: disabled}` in `agents/lead.md` to turn them off.
- This repository is public. `private/` and `out/` are ignored by git; keep client data there.
- Session history, client data included, stays on Anthropic until you delete it: `ant beta:sessions delete --session-id <id>`.
- `grow` can only reach the sites in `environments/growth.yaml`, and some of those may refuse automated reading.
