#!/usr/bin/env python3
"""Run the Ad Spend Autopsy agents. Nothing here posts, emails or charges anyone."""
import argparse
import json
import re
import sys
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / "private"
FATAL = (400, 401, 403, 404)


def resource_id(kind, name):
    lock = ROOT / "claude-lock.json"
    if not lock.exists():
        sys.exit("No claude-lock.json. Create the agents first: see swarm/README.md, Setup.")
    key = f"{kind}/{name}"
    for path, entry in json.loads(lock.read_text())["resources"].items():
        if path.removeprefix("./") == key:
            return entry["id"]
    sys.exit(f"{key} is not in claude-lock.json. Run `ant apply agents environments` again.")


def cents(text):
    amount = Decimal(text)
    if not amount.is_finite() or amount < 1:
        raise argparse.ArgumentTypeError("must be at least 1 (US dollars)")
    return str(int(amount * 100))


def handle(client, session_id, event, seen):
    """Process one event. Returns the stop reason once the turn is over, else None."""
    if event.id in seen:
        return None
    seen.add(event.id)
    if event.type == "agent.message":
        print("".join(b.text for b in event.content if b.type == "text"), flush=True)
    elif event.type in ("agent.tool_use", "agent.mcp_tool_use"):
        if event.evaluated_permission == "ask":
            # Runs are unattended, so a call the server is unsure about is refused.
            print(f"[denied] {event.name}", flush=True)
            client.beta.sessions.events.send(session_id, events=[{
                "type": "user.tool_confirmation", "tool_use_id": event.id, "result": "deny"}])
    elif event.type == "span.outcome_evaluation_end":
        print(f"[review {event.iteration + 1}] {event.result}: {event.explanation}", flush=True)
    elif event.type == "session.error":
        print(f"[error] {event.error.message}", file=sys.stderr, flush=True)
    elif event.type == "session.status_terminated":
        return "terminated"
    elif event.type == "session.status_idle" and event.stop_reason.type != "requires_action":
        return event.stop_reason.type
    return None


def follow(client, session_id):
    seen = set()
    while True:
        try:
            with client.beta.sessions.events.stream(session_id) as stream:
                # A stream carries only new events, so read what it missed from history.
                history = list(client.beta.sessions.events.list(session_id))
                answered = {e.tool_use_id for e in history if e.type == "user.tool_confirmation"}
                seen |= answered
                for events in (history, stream):
                    for event in events:
                        if stop := handle(client, session_id, event, seen):
                            return stop
        except anthropic.APIError as error:
            if getattr(error, "status_code", None) in FATAL:
                raise
            print(f"[reconnecting] {error}", file=sys.stderr, flush=True)
        time.sleep(2)


def download(client, session_id, folder, expected):
    saved = set()
    for attempt in range(5):  # outputs are listed a few seconds after the session goes idle
        for item in client.beta.files.list(scope_id=session_id, betas=["managed-agents-2026-04-01"]):
            # Take only the files we asked for, so a file name can never choose a path.
            if item.downloadable and item.filename in expected and item.filename not in saved:
                folder.mkdir(parents=True, exist_ok=True)
                client.beta.files.download(item.id).write_to_file(folder / item.filename)
                saved.add(item.filename)
        if saved == set(expected):
            break
        time.sleep(2)
    return saved


def run(client, agent, environment, title, task, rubric, files, expected, budget):
    agent_id = resource_id("agents", f"{agent}.md")
    environment_id = resource_id("environments", f"{environment}.yaml")
    uploaded = []
    try:
        resources = []
        for path, mount in files:
            with path.open("rb") as handle_:
                file_id = client.files.upload(file=handle_).id
            uploaded.append(file_id)
            resources.append({"type": "file", "file_id": file_id, "mount_path": mount})
        session = client.beta.sessions.create(
            agent=agent_id,
            environment_id=environment_id,
            title=title,
            async_tools={"type": "enabled"},
            budget={"type": "limit", "max_list_cost": {"amount": budget, "currency": "USD"}},
            resources=resources,
            initial_events=[{
                "type": "user.define_outcome",
                "description": task,
                "rubric": {"type": "text", "content": (ROOT / "rubrics" / rubric).read_text()},
                "max_iterations": 3,
            }],
        )
    finally:
        for file_id in uploaded:  # the session keeps its own copy
            try:
                client.files.delete(file_id)
            except anthropic.APIError as error:
                print(f"[warning] could not delete upload {file_id}: {error}", file=sys.stderr)
    print(f"Watch: https://platform.claude.com/workspaces/default/agents/sessions/{session.id}")

    stop = follow(client, session.id)
    folder = ROOT / "out" / f"{datetime.now():%Y-%m-%d-%H%M%S}-{agent}"
    saved = download(client, session.id, folder, expected)
    results = [o.result for o in client.beta.sessions.retrieve(session.id).outcome_evaluations or []]
    passed = bool(results) and results[-1] == "satisfied"
    missing = sorted(set(expected) - saved)
    print(f"\nStopped: {stop}. Quality check: {results[-1] if results else 'not reached'}.")
    if saved:
        print(f"Saved to {folder}")
    if missing:
        print(f"Missing: {', '.join(missing)}")
    if stop == "budget_reached":
        print("The spending cap was reached; use a higher --budget to finish next time.")
    print(f"Session {session.id} keeps its history until you delete it.")
    return 0 if passed and not missing else 1


def grow(client, args):
    business, pipeline = PRIVATE / "business.md", PRIVATE / "pipeline.csv"
    for path in (business, pipeline):
        if not path.exists():
            sys.exit(f"Missing {path}. See swarm/README.md, Setup.")
    if "TODO" in business.read_text():
        sys.exit(f"Fill in every TODO in {business} first: without a price and a link nobody can pay you.")
    focus = f" The owner asked for this focus: {args.focus}" if args.focus else ""
    return run(
        client, "lead", "growth", "Weekly sales kit",
        f"Today is {datetime.now():%Y-%m-%d}. Produce this week's sales kit: "
        f"/mnt/session/outputs/kit.md and /mnt/session/outputs/article.md.{focus}",
        "grow.md", [(business, "/business.md"), (pipeline, "/pipeline.csv")],
        ["kit.md", "article.md"], args.budget)


def teardown(client, args):
    if not args.client_agreed:
        sys.exit("This uploads the client's data to Anthropic, unlike the free tools on your site, which "
                 "upload nothing. Tell the client, get their agreement, then add --client-agreed.")
    paths = [*args.exports, *([args.context] if args.context else [])]
    for path in paths:
        if not path.is_file():
            sys.exit(f"Not a file: {path}")
    files = []
    for number, path in enumerate(args.exports, 1):
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", path.name)
        files.append((path, f"/data/{number}-{name}"))
    if args.context:
        files.append((args.context, "/context.md"))
    return run(
        client, "teardown", "teardown", "Client teardown",
        "Analyse the client's Google Ads exports and write /mnt/session/outputs/report.md for the "
        "client and /mnt/session/outputs/call-notes.md for the owner.",
        "teardown.md", files, ["report.md", "call-notes.md"], args.budget)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    p = commands.add_parser("grow", help="weekly prospects, replies, posts and an article")
    p.add_argument("--focus", help="for example: Shopify stores")
    p.add_argument("--budget", type=cents, default="1000", help="spending cap in US dollars (default 10)")
    p.set_defaults(run=grow)
    p = commands.add_parser("teardown", help="client report from Google Ads exports")
    p.add_argument("exports", nargs="+", type=Path)
    p.add_argument("--context", type=Path, help="notes on the business: margin, goals, what they sell")
    p.add_argument("--client-agreed", action="store_true", help="the client agreed to this processing")
    p.add_argument("--budget", type=cents, default="500", help="spending cap in US dollars (default 5)")
    p.set_defaults(run=teardown)
    args = parser.parse_args()
    sys.exit(args.run(anthropic.Anthropic(max_retries=5), args))


if __name__ == "__main__":
    main()
