#!/usr/bin/env python3
"""Act on the scheduled check: post notices, remind, open removals, and close what is resolved.

Usage: followup.py REPORT_JSON

For every listing that fails a criterion, an issue labelled `listing-check-failed`
is opened as the notice. At the last scheduled run before the removal is due, a
reminder is added. When the notice is older than GRACE_DAYS and the listing still
fails, a pull request that removes the entry is opened. When the listing passes
again, the notice is closed and a pending removal is withdrawn.

Nothing is written unless NOTIFY=true; otherwise the planned actions are printed.
"""
import datetime
import json
import os
import pathlib
import sys

from gh import ROOT, find_comment, gh, mentions, open_pull_requests, run

GRACE_DAYS = int(os.environ.get("GRACE_DAYS", "30"))
RUN_INTERVAL_DAYS = int(os.environ.get("RUN_INTERVAL_DAYS", "7"))
LABEL = "listing-check-failed"
TITLE = "Listing check failed: "
REMINDER = "<!-- removal-reminder -->"
NOTIFY = os.environ.get("NOTIFY") == "true"


def act(description, *command):
    print(description)
    if NOTIFY:
        run(*command)


def notice_body(entry_id, entry, problems):
    findings = "\n".join(f"- {p['message']}" for p in problems)
    people = mentions(entry)
    return (
        f"The listing `{entry_id}` no longer meets the [listing criteria](../blob/main/CRITERIA.md):\n\n{findings}\n\n"
        f"{people + ': ' if people else ''}if this is not resolved within {GRACE_DAYS} days, the listing is removed.\n\n"
        "**What to do**\n"
        "- If the cause is outside this repository (a dead link, a missing license, an archived repository), fix it there.\n"
        f"- If the listing itself has to change, open a pull request that edits `tools/{entry_id}.json`.\n"
        "- Then comment `/check` here to run the check again. This notice closes as soon as the listing passes.\n\n"
        f"Original request: {entry.get('request', 'unknown')}"
    )


def open_removal(entry_id, entry, notice):
    branch = f"remove/{entry_id}"
    people = mentions(entry)
    for command in (
        ["git", "checkout", "-B", branch, "origin/main"],
        ["git", "rm", "-q", f"tools/{entry_id}.json"],
        ["git", "-c", "user.name=github-actions[bot]", "-c",
         "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "-q", "-m", f"Remove {entry_id}"],
        ["git", "push", "--force", "origin", branch],
        ["gh", "pr", "create", "--head", branch, "--title", f"Remove {entry_id}",
         "--body", f"The listing has not met the criteria for {GRACE_DAYS} days.{' ' + people if people else ''}\n\nCloses #{notice['number']}."],
    ):
        run(*command)


def main(report_file):
    report = json.loads(pathlib.Path(report_file).read_text())
    notices = {
        issue["title"].removeprefix(TITLE): issue
        for issue in json.loads(gh("issue", "list", "--label", LABEL, "--state", "open", "--json", "number,title,createdAt", "--limit", "500"))
    }
    now = datetime.datetime.now(datetime.timezone.utc)

    for entry_id, problems in report.items():
        notice = notices.get(entry_id)
        branch = f"remove/{entry_id}"
        if not problems:
            if notice:
                act(f"close notice for {entry_id}", "gh", "issue", "close", str(notice["number"]),
                    "--comment", "The listing meets the criteria again.")
                if open_pull_requests(branch):
                    act(f"withdraw removal for {entry_id}", "gh", "pr", "close", branch, "--delete-branch",
                        "--comment", "The listing meets the criteria again.")
            continue

        entry = json.loads((ROOT / "tools" / f"{entry_id}.json").read_text())
        if not notice:
            act(f"open notice for {entry_id}", "gh", "issue", "create", "--title", f"{TITLE}{entry_id}",
                "--label", LABEL, "--body", notice_body(entry_id, entry, problems))
            continue

        age = (now - datetime.datetime.fromisoformat(notice["createdAt"].replace("Z", "+00:00"))).days
        if age >= GRACE_DAYS:
            if not open_pull_requests(branch):
                print(f"open removal for {entry_id}")
                if NOTIFY:
                    open_removal(entry_id, entry, notice)
        elif age + RUN_INTERVAL_DAYS >= GRACE_DAYS and not find_comment(notice["number"], REMINDER):
            people = mentions(entry)
            act(f"remind about {entry_id}", "gh", "issue", "comment", str(notice["number"]), "--body",
                f"{REMINDER}\n{people + ': ' if people else ''}this listing still does not meet the criteria. "
                "If that has not changed by the next scheduled check, a pull request that removes it is opened. "
                "Comment `/check` after fixing it.")


if __name__ == "__main__":
    main(sys.argv[1])
