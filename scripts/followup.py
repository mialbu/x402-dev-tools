#!/usr/bin/env python3
"""Act on the scheduled check: post notices, remind, open removals, and close what is resolved.

Usage: followup.py REPORT_JSON

For every listing that fails a criterion, an issue labelled `listing-check-failed`
is opened as the notice. At the last scheduled run before the removal is due, a
reminder is added. When the notice is older than GRACE_DAYS, the listing still
fails and the reminder has been given, a pull request that removes the entry is
opened. When the listing passes again, the notice is closed and a pending removal
is withdrawn. A listing whose check could not be completed is left untouched.

Nothing is written unless NOTIFY=true; otherwise the planned actions are printed.
"""
import datetime
import json
import os
import pathlib
import sys

from gh import ROOT, close_pull_requests, find_comment, head_commit, mentions, open_issues, open_pull_requests, run, run_checks

GRACE_DAYS = int(os.environ.get("GRACE_DAYS", "30"))
RUN_INTERVAL_DAYS = int(os.environ.get("RUN_INTERVAL_DAYS", "7"))
LABEL = "listing-check-failed"
TITLE = "Listing check failed: "
REMINDER = "<!-- removal-reminder -->"
RESOLVED = "The listing meets the criteria again."
NOTIFY = os.environ.get("NOTIFY") == "true"


def act(description, *command):
    """Print what is done and do it, or only print it while notifications are switched off."""
    print(description)
    if NOTIFY:
        run(*command)


def notice_body(entry_id, entry, problems):
    findings = "\n".join(f"- **{p['criterion']}**: {p['message']}" for p in problems)
    people = mentions(entry)
    return (
        f"The listing `{entry_id}` no longer meets the [listing criteria](../blob/main/CRITERIA.md):\n\n{findings}\n\n"
        f"{people + ': ' if people else ''}if this is not resolved within {GRACE_DAYS} days, the listing is removed.\n\n"
        "**What to do**\n"
        "- If the cause is outside this repository (a dead link, a missing license, an archived repository), fix it there.\n"
        f"- If the listing itself has to change, open a pull request that edits `tools/{entry_id}.json`.\n"
        "- Then comment `/check` here to run the check again. The requester, the listing's contacts and maintainers can do that; "
        "anyone else can leave a comment for a maintainer. This notice closes as soon as the listing passes.\n\n"
        f"Original request: {entry.get('request', 'unknown')}"
    )


def remind(entry_id, entry, notice):
    """Comment on the notice one scheduled run before the removal is due."""
    people = mentions(entry)
    act(f"remind about {entry_id}", "gh", "issue", "comment", str(notice["number"]), "--body",
        f"{REMINDER}\n{people + ': ' if people else ''}this listing still does not meet the criteria. "
        "If that has not changed by the next scheduled check, a pull request that removes it is opened. "
        "Comment `/check` after fixing it.")


def open_removal(entry_id, entry, notice):
    """Open the pull request that deletes the entry. A maintainer still has to merge it."""
    branch = f"remove/{entry_id}"
    people = mentions(entry)
    start = head_commit()
    try:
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
        run_checks(branch, head_commit())
    finally:
        # Back to where the run started, also after a failure, so the next listing is not
        # handled from the removal branch or with this entry's file missing.
        run("git", "checkout", "-q", "--force", "--detach", start)


def follow_up(entry_id, problems, notice, now):
    """Take the next step for one listing. `notice` is its open notice issue, or None."""
    branch = f"remove/{entry_id}"
    if any(p["criterion"] == "check-error" for p in problems):
        print(f"skip {entry_id}: the check could not be completed")
        return
    # Passing: close the notice and withdraw a pending removal.
    if not problems:
        if notice:
            act(f"close notice for {entry_id}", "gh", "issue", "close", str(notice["number"]), "--comment", RESOLVED)
            if open_pull_requests(branch):
                print(f"withdraw removal for {entry_id}")
                if NOTIFY:
                    close_pull_requests(branch, RESOLVED)
        return

    # Failing for the first time: open the notice. That starts the grace period.
    entry = json.loads((ROOT / "tools" / f"{entry_id}.json").read_text())
    if not notice:
        act(f"open notice for {entry_id}", "gh", "issue", "create", "--title", f"{TITLE}{entry_id}",
            "--label", LABEL, "--body", notice_body(entry_id, entry, problems))
        return

    # Failing with a notice: nothing until the last run before the removal is due, then the
    # reminder, then at the following run the removal.
    age = (now - datetime.datetime.fromisoformat(notice["created_at"].replace("Z", "+00:00"))).days
    reminded = find_comment(notice["number"], REMINDER) is not None
    if age + RUN_INTERVAL_DAYS < GRACE_DAYS:
        return
    if not reminded and GRACE_DAYS > RUN_INTERVAL_DAYS:
        # Also covers a skipped run: nobody is removed without having been reminded first.
        remind(entry_id, entry, notice)
    elif age >= GRACE_DAYS and not open_pull_requests(branch):
        print(f"open removal for {entry_id}")
        if NOTIFY:
            open_removal(entry_id, entry, notice)


def main(report_file):
    report = json.loads(pathlib.Path(report_file).read_text())
    # Notices are found by their title, which ends with the listing's id.
    notices = {issue["title"].removeprefix(TITLE): issue for issue in open_issues(LABEL)}
    now = datetime.datetime.now(datetime.timezone.utc)
    failed = False

    for entry_id, problems in report.items():
        try:
            follow_up(entry_id, problems, notices.get(entry_id), now)
        except Exception as error:  # noqa: BLE001 - one listing must not stop the others
            failed = True
            print(f"error for {entry_id}: {error}")

    # A notice whose listing was removed in the meantime has nothing left to track.
    for entry_id, notice in notices.items():
        if entry_id not in report and not (ROOT / "tools" / f"{entry_id}.json").exists():
            act(f"close notice for removed listing {entry_id}", "gh", "issue", "close", str(notice["number"]),
                "--comment", "This listing no longer exists.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
