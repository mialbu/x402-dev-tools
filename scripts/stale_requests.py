#!/usr/bin/env python3
"""Warn about and close listing requests that have not passed the check for a while.

Usage: stale_requests.py

A request that has been failing for WARN_DAYS gets a warning. One that is still
failing after CLOSE_DAYS, and was warned, is closed. The clock starts at the last
check, so editing the request or commenting `/check` restarts it.
"""
import datetime
import os

from gh import find_comment, open_issues, run

WARN_DAYS = int(os.environ.get("WARN_DAYS", "5"))
CLOSE_DAYS = int(os.environ.get("CLOSE_DAYS", "7"))
CHECK = "<!-- listing-check -->"
WARNING = "<!-- closing-soon -->"


def when(timestamp):
    """A GitHub timestamp as a datetime."""
    return datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00"))


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    for request in open_issues("listing-request", "needs-changes"):
        number = str(request["number"])
        result = find_comment(number, CHECK)
        if not result:
            continue
        # The result comment is updated in place at every check, so its time is the last check.
        checked = when(result["updated_at"])
        warning = find_comment(number, WARNING)
        # A warning from before the last check belongs to an earlier round and does not count.
        warned = warning is not None and when(warning["created_at"]) > checked
        failing_for = (now - checked).days
        if warned and failing_for >= CLOSE_DAYS:
            print(f"close request {number}")
            run("gh", "issue", "close", number, "--reason", "not planned", "--comment",
                f"Closing because this request has not met the listing criteria for {CLOSE_DAYS} days. "
                "Comment `/check` at any time; that reopens it and runs the check again.")
        elif not warned and failing_for >= WARN_DAYS:
            print(f"warn request {number}")
            run("gh", "issue", "comment", number, "--body",
                f"{WARNING}\nThis request has not met the listing criteria for {failing_for} days and is closed "
                f"after {CLOSE_DAYS}. Edit the issue, or comment `/check` once it is fixed.")


if __name__ == "__main__":
    main()
