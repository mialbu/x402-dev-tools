#!/usr/bin/env python3
"""Recognise a listing request that did not come from the form in the browser, and print
`request=true` or `request=false`.

Usage: recognise_request.py >> "$GITHUB_OUTPUT"
Reads ISSUE_NUMBER, ISSUE_BODY, REQUESTER, LABELS, EVENT, ACTION and ASSOCIATION from the environment.

`gh` and the API ignore issue forms, and only maintainers can add labels. So an issue whose
text has the fields of a form gets the label of that form here. Anything else that someone
from outside opens is answered with where to find the forms.
"""
import json
import os

from gh import MAINTAINERS, gh, repo
from parse_issue import sections

REQUEST = "listing-request"
OUTDATED = "listing-outdated"


def form_label(body):
    """The label of the form whose fields the text has, or None."""
    fields = sections(body)
    if "Name" in fields and ("Repository" in fields or "URL of /supported" in fields):
        return REQUEST
    if "Listing" in fields and "What is outdated or wrong" in fields:
        return OUTDATED
    return None


def explain(issue, requester):
    """Say where the forms are, and how to send a request without a browser."""
    base = f"https://github.com/{repo()}"
    gh("issue", "comment", issue, "--body",
       f"@{requester} this issue doesn't have the fields of a listing request, so it can't be checked. "
       f"Please use the form for a [tool]({base}/issues/new?template=tool.yml) or a "
       f"[facilitator]({base}/issues/new?template=facilitator.yml).\n\n"
       f"If you use `gh` or the API, edit this issue and add the fields as described in the "
       f"[README]({base}#requests-with-gh-or-the-api). The check then starts by itself.")


def main():
    issue = str(int(os.environ["ISSUE_NUMBER"]))
    # `gh` output is captured, so nothing but the `request` line reaches the step output.
    if REQUEST in json.loads(os.environ["LABELS"]):
        print("request=true")
        return

    label = form_label(os.environ["ISSUE_BODY"])
    if label:
        gh("issue", "edit", issue, "--add-label", label)
    elif (os.environ["EVENT"], os.environ["ACTION"]) == ("issues", "opened") and os.environ["ASSOCIATION"] not in MAINTAINERS:
        explain(issue, os.environ["REQUESTER"])
    print(f"request={'true' if label == REQUEST else 'false'}")


if __name__ == "__main__":
    main()
