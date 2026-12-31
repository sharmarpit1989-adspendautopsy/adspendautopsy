# Ad Spend Autopsy swarm

Two jobs, run on Claude Managed Agents:

| Command | Who does it | What you get in `out/` |
|---|---|---|
| `grow` | Growth lead, with Demand scouts and a Content writer | `kit.md` (prospects with replies to paste, posts, email replies for enquiries) and `article.md` |
| `teardown` | Teardown analyst, with no internet access | `report.md` for the client and `video-script.md` for your 10-minute video |

A separate reviewer checks each result against `rubrics/` and sends it back up to three times. The agents cannot post, message or charge anyone: you review and send. They do not guarantee income.

## The website

The live site is on Cloudflare Pages and is newer than `adspendautopsy-github/` in this repository. Do not deploy that folder: it would remove `/review` and other live pages.

## Setup

1. Install: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` (in `swarm/`), and the [`ant` CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart), 2.18.0 or later.
2. Sign in: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`
3. Create the agents, from `swarm/`: `ant apply agents environments`. Commit the `claude-lock.json` it writes. Run it again after editing an agent.
4. Check `business.md`. It holds the only facts the agents may state about you. It is public, so keep anything private out of it.

## Every week

```sh
.venv/bin/python swarm.py grow --focus "Shopify stores"
```

Post what you like, then add a row to `private/pipeline.csv` for each source. The next run reads it and favours what led to paid reviews.

## When a client says yes by email

```sh
.venv/bin/python swarm.py teardown search-terms.csv campaigns.csv --context notes.md --client-agreed
```

The site says the free tools upload nothing, and /review says a client's data is not shared with anyone else. This command uploads the exports to Anthropic, so get the client's agreement first. Check the figures listed in `video-script.md` before you send the report.

## Cost and data

- Each run has a spending cap: $10 for `grow`, $5 for `teardown`. Change it with `--budget`.
- Dynamic workflows are on for the Growth lead, for weeks with many communities to cover. They use extra tokens; set `workflows: {type: disabled}` in `agents/lead.md` to turn them off.
- This repository is public. `private/` and `out/` are ignored by git; keep client data there.
- Session history, client data included, stays on Anthropic until you delete it: `ant beta:sessions delete --session-id <id>`.
- `grow` can only reach the sites in `environments/growth.yaml`, and some of those may refuse automated reading.
