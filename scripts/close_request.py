#!/usr/bin/env python3
"""Close the pull request the workflows opened for a request that was closed.

Usage: close_request.py
Reads ISSUE_NUMBER from the environment.

Only the request's own branch in this repository counts, so a pull request by someone
else that mentions the request is left alone. After a merge there is nothing to close.
"""
import os

from gh import close_pull_requests


def main():
    issue = str(int(os.environ["ISSUE_NUMBER"]))
    close_pull_requests(f"listing/request-{issue}",
                        f"The request #{issue} was closed, so this listing is not added. See the request for the reason.")


if __name__ == "__main__":
    main()
