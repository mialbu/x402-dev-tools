#!/usr/bin/env python3
"""Run the check again for one listing when someone comments `/check` on its notice.

Usage: recheck_notice.py
Reads ISSUE_NUMBER, ISSUE_TITLE, COMMENTER and ASSOCIATION from the environment.

Only the listing's requester, its contacts and maintainers may trigger it; anyone
else is ignored without a reply. The title is untrusted: the id taken from it must
match the pattern of a listing id.
"""
import json
import os
import re
import sys

import check
from gh import MAINTAINERS, ROOT, close_pull_requests, run

TITLE = re.compile(r"Listing check failed: ([a-z0-9]+(?:-[a-z0-9]+)*)")


def main():
    issue = str(int(os.environ["ISSUE_NUMBER"]))
    # Find the listing the notice is about.
    match = TITLE.fullmatch(os.environ["ISSUE_TITLE"])
    path = ROOT / "tools" / f"{match.group(1)}.json" if match else None
    entry = check.load(path) if path and path.exists() else {}
    # Who may trigger the check.
    allowed = {name.lower() for name in [entry.get("requested_by"), *entry.get("contacts", [])] if name}
    if os.environ["COMMENTER"].lower() not in allowed and os.environ["ASSOCIATION"] not in MAINTAINERS:
        return
    if not entry:
        run("gh", "issue", "comment", issue, "--body", "This notice does not belong to a current listing.")
        return

    # Check the one listing, with the network checks, against all the others.
    listed = [check.load(p) for p in sorted((ROOT / "tools").glob("*.json"))]
    problems = check.check_entry(path, entry, [e for e in listed if e.get("id") and e.get("name")], run_live=True)

    if any(criterion == "check-error" for criterion, _ in problems):
        run("gh", "issue", "comment", issue, "--body", "The check could not be completed. Comment `/check` to try again.")
    elif problems:
        findings = "\n".join(f"- **{criterion}**: {message}" for criterion, message in problems)
        run("gh", "issue", "comment", issue, "--body", f"The listing still does not meet the criteria:\n\n{findings}")
    else:
        run("gh", "issue", "close", issue, "--comment", "The listing meets the criteria again.")
        close_pull_requests(f"remove/{entry['id']}", "The listing meets the criteria again.")


if __name__ == "__main__":
    sys.exit(main())
