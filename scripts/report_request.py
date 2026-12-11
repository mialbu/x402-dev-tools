#!/usr/bin/env python3
"""Comment the result of a listing request and, if it passed, open the pull request that adds the entry.

Usage: report_request.py ENTRY_FILE RESULT_FILE
RESULT_FILE is the report that `check.py --json` wrote for the request.
Reads ISSUE_NUMBER and ISSUE_STATE from the environment and uses the `gh` and `git` CLIs.
"""
import datetime
import json
import os
import pathlib
import sys

from gh import ROOT, close_pull_requests, head_commit, open_pull_requests, run, run_checks, upsert_comment

MARKER = "<!-- listing-check -->"
CRITERIA = "[listing criteria](../blob/main/CRITERIA.md)"
RETRY = "To run the check again, edit the issue, or comment `/check` if you fixed something outside of it."


def read_findings(result_file):
    """The findings for the request, or None if the check did not get as far as writing its report."""
    try:
        report = json.loads(pathlib.Path(result_file).read_text())
        (findings,) = report.values()    # the report holds exactly one entry: the request
        return findings
    except (OSError, ValueError):
        return None


def main(entry_file, result_file):
    entry = json.loads(pathlib.Path(entry_file).read_text())
    findings = read_findings(result_file)
    issue = str(int(os.environ["ISSUE_NUMBER"]))
    # One branch per request, so an edited request updates or withdraws its own pull request.
    branch = f"listing/request-{issue}"
    target = ROOT / "tools" / f"{entry.get('id')}.json"
    checked = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    def comment(body):
        # The time makes every check visible and restarts the clock for stale requests.
        upsert_comment(issue, MARKER, f"{body}\n\n_Last checked: {checked}._")

    if findings is None or any(finding["criterion"] == "check-error" for finding in findings):
        # The check failed to run, which says nothing about the request. Leave the labels as they are.
        comment(f"The check could not be completed, so this says nothing about your request yet. {RETRY}")
        return

    # guard_request.py has already made sure that a closed request may come back.
    if os.environ.get("ISSUE_STATE") == "closed":
        run("gh", "issue", "reopen", issue)

    # Failed: say why, and withdraw the pull request of an earlier, passing version.
    if findings:
        problems = "\n".join(f"- **{finding['criterion']}**: {finding['message']}" for finding in findings)
        comment(
            f"This request does not meet the {CRITERIA} yet:\n\n{problems}\n\n{RETRY} "
            "A request that has not passed for 7 days is closed; commenting `/check` on it runs the check again."
        )
        run("gh", "issue", "edit", issue, "--add-label", "needs-changes", "--remove-label", "meets-criteria")
        close_pull_requests(branch, "The request no longer meets the listing criteria.")
        return

    # Passed: put the entry on the request's branch and open the pull request, or update the existing one.
    # The id is reduced to [a-z0-9-] by parse_issue.py, so it is safe as a file name.
    target.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n")
    run("git", "config", "user.name", "github-actions[bot]")
    run("git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    run("git", "checkout", "-B", branch)
    run("git", "add", str(target))
    run("git", "commit", "-m", f"Add {entry['id']}")
    run("git", "push", "--force", "origin", branch)
    if not open_pull_requests(branch):
        run("gh", "pr", "create", "--head", branch, "--title", f"Add listing requested in #{issue}",
            "--body", f"Adds the listing requested in #{issue}.\n\nCloses #{issue}.")
    run_checks(branch, head_commit())    # GitHub holds the checks of a pull request opened by a workflow
    # Only now is it true that a pull request exists.
    comment(f"This request meets the {CRITERIA}. A pull request that adds the entry has been opened for a maintainer to merge.")
    run("gh", "issue", "edit", issue, "--add-label", "meets-criteria", "--remove-label", "needs-changes")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
