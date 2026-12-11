#!/usr/bin/env python3
"""Decide whether a request may be checked, and print `proceed=true` or `proceed=false`.

Usage: guard_request.py >> "$GITHUB_OUTPUT"
Reads ISSUE_NUMBER, ISSUE_URL, ISSUE_STATE and AUTHOR from the environment.

Two kinds of request are not checked:
  - One whose listing already exists. It is answered with how to change the listing.
  - One that a maintainer closed. It stays closed until a maintainer reopens it;
    the author commenting `/check` or reopening it does not bring it back.

Everything else is checked, including a request that the workflows closed because
it stayed failing, or that its author closed.
"""
import json
import os

from gh import ROOT, declined_by_maintainer, gh, upsert_comment

RESULT = "<!-- listing-check -->"
DECLINED_MARKER = "<!-- declined -->"
DECLINED = ("This request was closed by a maintainer. It is not checked again, and `/check` does not reopen it. "
            "A maintainer can reopen it.")


def listing_for(request_url):
    """The id of the listing that was added from this request, or None."""
    for path in sorted((ROOT / "tools").glob("*.json")):
        try:
            entry = json.loads(path.read_text())
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("request") == request_url:
            return path.stem
    return None


def main():
    issue = str(int(os.environ["ISSUE_NUMBER"]))
    is_open = os.environ["ISSUE_STATE"] == "open"
    # `gh` output is captured, so nothing but the `proceed` line reaches the step output.

    listed = listing_for(os.environ["ISSUE_URL"])
    if listed:
        upsert_comment(issue, RESULT, "This request is already listed. To change the listing, open a pull request "
                                      f"that edits `tools/{listed}.json`.")
        if is_open:
            gh("issue", "close", issue)
        print("proceed=false")
        return

    if declined_by_maintainer(issue, os.environ["AUTHOR"]):
        upsert_comment(issue, DECLINED_MARKER, DECLINED)
        if is_open:    # the author reopened it
            gh("issue", "close", issue, "--reason", "not planned")
        print("proceed=false")
        return

    print("proceed=true")


if __name__ == "__main__":
    main()
