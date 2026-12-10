#!/usr/bin/env python3
"""Act on the scheduled check: post notices, close resolved ones, open removals.

Usage: followup.py REPORT_JSON

For every listing that fails a criterion, an issue labelled `listing-check-failed`
is opened as the notice. When such an issue is older than GRACE_DAYS and the
listing still fails, a pull request that removes the entry is opened. When the
listing passes again, the issue is closed and a pending removal is withdrawn.

Nothing is written unless NOTIFY=true; otherwise the planned actions are printed.
"""
import datetime
import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GRACE_DAYS = 30
LABEL = "listing-check-failed"
NOTIFY = os.environ.get("NOTIFY") == "true"


def gh(*args):
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True, cwd=ROOT).stdout


def act(description, *command):
    print(description)
    if NOTIFY:
        subprocess.run(command, check=True, cwd=ROOT)


def main(report_file):
    report = json.loads(pathlib.Path(report_file).read_text())
    notices = {
        issue["title"].removeprefix("Listing check failed: "): issue
        for issue in json.loads(gh("issue", "list", "--label", LABEL, "--state", "open", "--json", "number,title,createdAt", "--limit", "500"))
    }
    now = datetime.datetime.now(datetime.timezone.utc)

    for entry_id, problems in report.items():
        notice = notices.get(entry_id)
        if not problems:
            if notice:
                act(f"close notice for {entry_id}", "gh", "issue", "close", str(notice["number"]),
                    "--comment", "The listing meets the criteria again.")
                if gh("pr", "list", "--head", f"remove/{entry_id}", "--json", "number", "--jq", "length").strip() != "0":
                    act(f"withdraw removal for {entry_id}", "gh", "pr", "close", f"remove/{entry_id}", "--delete-branch",
                        "--comment", "The listing meets the criteria again.")
            continue
        entry = json.loads((ROOT / "tools" / f"{entry_id}.json").read_text())
        if not notice:
            requester = f"@{entry['requested_by']}" if entry.get("requested_by") else "the requester"
            findings = "\n".join(f"- {p['message']}" for p in problems)
            body = (
                f"The listing `{entry_id}` no longer meets the [listing criteria](../blob/main/CRITERIA.md):\n\n{findings}\n\n"
                f"{requester}: if this is not resolved within {GRACE_DAYS} days, the listing is removed. "
                f"Original request: {entry.get('request', 'unknown')}"
            )
            act(f"open notice for {entry_id}", "gh", "issue", "create", "--title", f"Listing check failed: {entry_id}",
                "--label", LABEL, "--body", body)
            continue
        opened = datetime.datetime.fromisoformat(notice["createdAt"].replace("Z", "+00:00"))
        if (now - opened).days < GRACE_DAYS:
            continue
        branch = f"remove/{entry_id}"
        if gh("pr", "list", "--head", branch, "--json", "number", "--jq", "length").strip() != "0":
            continue
        print(f"open removal for {entry_id}")
        if NOTIFY:
            for command in (
                ["git", "checkout", "-B", branch, "origin/main"],
                ["git", "rm", "-q", f"tools/{entry_id}.json"],
                ["git", "-c", "user.name=github-actions[bot]", "-c",
                 "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "-q", "-m", f"Remove {entry_id}"],
                ["git", "push", "--force", "origin", branch],
                ["gh", "pr", "create", "--head", branch, "--title", f"Remove {entry_id}",
                 "--body", f"The listing has not met the criteria for {GRACE_DAYS} days.\n\nCloses #{notice['number']}."],
            ):
                subprocess.run(command, check=True, cwd=ROOT)


if __name__ == "__main__":
    main(sys.argv[1])
