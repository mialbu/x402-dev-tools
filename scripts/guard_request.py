#!/usr/bin/env python3
"""Decide whether a request may be checked, and print `proceed=true` or `proceed=false`.

Usage: guard_request.py >> "$GITHUB_OUTPUT"
Reads ISSUE_NUMBER, ISSUE_STATE, EVENT_ACTION, SENDER, AUTHOR and AUTHOR_ASSOCIATION from the environment.

A request that a maintainer closed stays closed. Only a request closed by the
workflows (after it stayed failing) or by its own author can be brought back,
by the author commenting `/check` or reopening it.
"""
import os

from gh import BOT, MAINTAINERS, gh, last_closed_by, upsert_comment

MARKER = "<!-- declined -->"
DECLINED = "This request was closed by a maintainer. It is not checked again, and `/check` does not reopen it."


def main():
    issue = str(int(os.environ["ISSUE_NUMBER"]))
    author = os.environ["AUTHOR"]
    closed = os.environ["ISSUE_STATE"] == "closed"
    # Reopening is only in question for the author; a maintainer may reopen anything.
    reopened_by_author = (os.environ.get("EVENT_ACTION") == "reopened" and os.environ.get("SENDER") == author
                          and os.environ.get("AUTHOR_ASSOCIATION") not in MAINTAINERS)
    if not closed and not reopened_by_author:
        print("proceed=true")
        return
    if last_closed_by(issue) in (BOT, author, None):
        print("proceed=true")
        return
    upsert_comment(issue, MARKER, DECLINED)
    if not closed:
        gh("issue", "close", issue, "--reason", "not planned")  # captured: stdout is the step output
    print("proceed=false")


if __name__ == "__main__":
    main()
