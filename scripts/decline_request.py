#!/usr/bin/env python3
"""Close the request of a listing pull request that a maintainer closed without merging it.

Usage: decline_request.py
Reads PULL_NUMBER and BRANCH from the environment.

The workflow runs this only for the workflows' own pull requests. When the workflows close
one themselves, GitHub starts no run, so a request that only fails its check stays open.
"""
import json
import os
import re

from gh import DECLINED_ON_PULL, gh, repo, run

BRANCH = re.compile(r"listing/request-([1-9][0-9]*)")


def main():
    pull = int(os.environ["PULL_NUMBER"])
    match = BRANCH.fullmatch(os.environ["BRANCH"])
    if not match:
        return
    issue = match.group(1)
    request = json.loads(gh("api", f"repos/{repo()}/issues/{issue}"))

    if request["state"] == "open":
        # The comment comes first: guard_request.py reads the decision from it.
        run("gh", "issue", "comment", issue, "--body",
            f"{DECLINED_ON_PULL}\n@{request['user']['login']} this request was declined. Any reason given is on #{pull}. "
            "A maintainer can reopen it.")
        run("gh", "issue", "close", issue, "--reason", "not planned")

    ref = f"refs/heads/{match.group(0)}"
    if any(found["ref"] == ref for found in json.loads(gh("api", f"repos/{repo()}/git/matching-refs/heads/{match.group(0)}"))):
        gh("api", "-X", "DELETE", f"repos/{repo()}/git/{ref}")


if __name__ == "__main__":
    main()
