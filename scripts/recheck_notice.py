#!/usr/bin/env python3
"""Run the check again for one listing when someone comments `/check` on its notice.

Usage: recheck_notice.py
Reads ISSUE_NUMBER, ISSUE_TITLE, COMMENTER and ASSOCIATION from the environment.

Only the listing's requester, its contacts and maintainers may trigger it. The
title is untrusted: the id taken from it must match the pattern of a listing id.
"""
import json
import os
import re
import sys

import check
from gh import MAINTAINERS, ROOT, open_pull_requests, run

TITLE = re.compile(r"^Listing check failed: ([a-z0-9]+(?:-[a-z0-9]+)*)$")


def main():
    issue = str(int(os.environ["ISSUE_NUMBER"]))
    match = TITLE.match(os.environ["ISSUE_TITLE"])
    path = ROOT / "tools" / f"{match.group(1)}.json" if match else None
    if not path or not path.exists():
        run("gh", "issue", "comment", issue, "--body", "This notice does not belong to a current listing.")
        return
    entry = json.loads(path.read_text())
    allowed = {entry.get("requested_by"), *entry.get("contacts", [])} - {None}
    if os.environ["COMMENTER"] not in allowed and os.environ["ASSOCIATION"] not in MAINTAINERS:
        return

    listed = [json.loads(p.read_text()) for p in sorted((ROOT / "tools").glob("*.json"))]
    others = [e for e in listed if e.get("id") != entry["id"]]
    problems = check.structural(entry, path, others, entry.get("migrated", False))
    if not any(criterion == "format" for criterion, _ in problems):
        problems += check.live(entry)

    if problems:
        findings = "\n".join(f"- {message}" for _, message in problems)
        run("gh", "issue", "comment", issue, "--body", f"The listing still does not meet the criteria:\n\n{findings}")
        return
    run("gh", "issue", "close", issue, "--comment", "The listing meets the criteria again.")
    branch = f"remove/{entry['id']}"
    if open_pull_requests(branch):
        run("gh", "pr", "close", branch, "--delete-branch", "--comment", "The listing meets the criteria again.")


if __name__ == "__main__":
    sys.exit(main())
