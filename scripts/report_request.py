#!/usr/bin/env python3
"""Comment the result of a listing request and, if it passed, open the pull request that adds the entry.

Usage: report_request.py ENTRY_FILE RESULT_FILE
Reads ISSUE_NUMBER, ISSUE_URL and PASSED from the environment and uses the `gh` and `git` CLIs.
"""
import datetime
import json
import os
import pathlib
import sys

from gh import ROOT, gh, open_pull_requests, run, upsert_comment

MARKER = "<!-- listing-check -->"
CRITERIA = "[listing criteria](../blob/main/CRITERIA.md)"


def main(entry_file, result_file):
    entry = json.loads(pathlib.Path(entry_file).read_text())
    findings = [line for line in pathlib.Path(result_file).read_text().splitlines() if ": [" in line]
    issue = str(int(os.environ["ISSUE_NUMBER"]))
    passed = os.environ["PASSED"] == "true"
    # One branch per request, so an edited request updates or withdraws its own pull request.
    branch = f"listing/request-{issue}"
    target = ROOT / "tools" / f"{entry['id']}.json"

    if target.exists() and json.loads(target.read_text()).get("request") == os.environ["ISSUE_URL"]:
        upsert_comment(issue, MARKER, f"This request is already listed. To change the listing, open a pull request that edits `tools/{entry['id']}.json`.")
        run("gh", "issue", "close", issue)
        return

    if passed:
        body = f"This request meets the {CRITERIA}. A pull request that adds the entry has been opened for a maintainer to merge."
    else:
        problems = "\n".join(f"- {line.split(': ', 1)[1]}" for line in findings)
        body = (
            f"This request does not meet the {CRITERIA} yet:\n\n{problems}\n\n"
            "To run the check again, edit the issue, or comment `/check` if you fixed something outside of it. "
            "A request that has not passed for 7 days is closed; reopening it runs the check again."
        )
    # The time makes every check visible and restarts the clock for stale requests.
    checked = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    upsert_comment(issue, MARKER, f"{body}\n\n_Last checked: {checked}._")
    run("gh", "issue", "edit", issue, "--add-label", "meets-criteria" if passed else "needs-changes",
        "--remove-label", "needs-changes" if passed else "meets-criteria")

    if not passed:
        if open_pull_requests(branch):
            run("gh", "pr", "close", branch, "--delete-branch", "--comment", "The request no longer meets the listing criteria.")
        return

    # The id is reduced to [a-z0-9-] by parse_issue.py, so it is safe as a file name.
    target.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n")
    run("git", "config", "user.name", "github-actions[bot]")
    run("git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    run("git", "checkout", "-B", branch)
    run("git", "add", str(target))
    run("git", "commit", "-m", f"Add {entry['id']}")
    run("git", "push", "--force", "origin", branch)
    if not open_pull_requests(branch):
        run("gh", "pr", "create", "--head", branch, "--title", f"Add {entry['id']}",
            "--body", f"Adds the listing requested in #{issue}.\n\nCloses #{issue}.")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
