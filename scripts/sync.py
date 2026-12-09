#!/usr/bin/env python3
"""Open a pull request in the docs repository with the regenerated listing pages.

Usage: sync.py PAGES_DIR
Reads DOCS_REPO (owner/name), DOCS_PATH and GH_TOKEN from the environment.

The commit is created through the GitHub API, so GitHub signs it and it passes
a signed-commits rule.
"""
import base64
import json
import os
import pathlib
import subprocess
import sys

BRANCH = "dev-tools/sync"


def gh(*args, stdin=None):
    return subprocess.run(["gh", *args], input=stdin, capture_output=True, text=True, check=True).stdout


def main(pages_dir):
    repo, docs_path = os.environ["DOCS_REPO"], os.environ.get("DOCS_PATH", "docs/dev-tools")
    owner, name = repo.split("/")
    default_branch = gh("api", f"repos/{repo}", "--jq", ".default_branch").strip()
    head = gh("api", f"repos/{repo}/git/ref/heads/{default_branch}", "--jq", ".object.sha").strip()

    additions = []
    for page in sorted(pathlib.Path(pages_dir).glob("*.md")):
        current = subprocess.run(
            ["gh", "api", f"repos/{repo}/contents/{docs_path}/{page.name}?ref={default_branch}", "--jq", ".content"],
            capture_output=True, text=True,
        ).stdout
        if base64.b64decode(current).decode() != page.read_text():
            additions.append({"path": f"{docs_path}/{page.name}", "contents": base64.b64encode(page.read_bytes()).decode()})
    if not additions:
        print("The docs are up to date.")
        return

    subprocess.run(["gh", "api", "-X", "DELETE", f"repos/{repo}/git/refs/heads/{BRANCH}"], capture_output=True)
    gh("api", f"repos/{repo}/git/refs", "-f", f"ref=refs/heads/{BRANCH}", "-f", f"sha={head}")
    mutation = "mutation($input: CreateCommitOnBranchInput!) { createCommitOnBranch(input: $input) { commit { oid } } }"
    payload = {
        "query": mutation,
        "variables": {"input": {
            "branch": {"repositoryNameWithOwner": repo, "branchName": BRANCH},
            "expectedHeadOid": head,
            "message": {"headline": "docs(dev-tools): update third-party listings"},
            "fileChanges": {"additions": additions},
        }},
    }
    gh("api", "graphql", "--input", "-", stdin=json.dumps(payload))
    if gh("pr", "list", "--repo", repo, "--head", BRANCH, "--json", "number", "--jq", "length").strip() == "0":
        gh("pr", "create", "--repo", repo, "--head", BRANCH, "--title", "docs(dev-tools): update third-party listings",
           "--body", f"Regenerated from https://github.com/{os.environ.get('GITHUB_REPOSITORY', owner + '/dev-tools')}. Do not edit these pages here.")


if __name__ == "__main__":
    main(sys.argv[1])
