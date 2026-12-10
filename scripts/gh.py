"""Small helpers around the `gh` CLI shared by the workflow scripts."""
import json
import os
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
MAINTAINERS = ("OWNER", "MEMBER", "COLLABORATOR")


def gh(*args):
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True, cwd=ROOT).stdout


def run(*command):
    subprocess.run(command, check=True, cwd=ROOT)


def repo():
    return os.environ.get("GH_REPO") or os.environ["GITHUB_REPOSITORY"]


def comments(issue):
    return json.loads(gh("api", f"repos/{repo()}/issues/{issue}/comments?per_page=100"))


def open_issues(*labels):
    """Open issues that carry all the labels. Uses the REST list, which is consistent right after a write."""
    path = f"repos/{repo()}/issues?state=open&per_page=100&labels={','.join(labels)}"
    lines = gh("api", "--paginate", path, "--jq", ".[] | @json").splitlines()
    return [issue for issue in map(json.loads, lines) if "pull_request" not in issue]


def find_comment(issue, marker):
    """The newest comment on the issue that carries the hidden marker, or None."""
    found = [c for c in comments(issue) if marker in c["body"]]
    return found[-1] if found else None


def upsert_comment(issue, marker, body):
    """Create the marked comment, or update it in place so the issue keeps a single one."""
    text = f"{marker}\n{body}"
    existing = find_comment(issue, marker)
    if existing:
        gh("api", "-X", "PATCH", f"repos/{repo()}/issues/comments/{existing['id']}", "-f", f"body={text}")
    else:
        gh("api", f"repos/{repo()}/issues/{issue}/comments", "-f", f"body={text}")


def open_pull_requests(branch):
    return int(gh("pr", "list", "--head", branch, "--json", "number", "--jq", "length").strip())


def mentions(entry):
    """The people to notify about a listing: the requester and up to two contacts."""
    names = [entry.get("requested_by"), *entry.get("contacts", [])]
    return " ".join(f"@{name}" for name in dict.fromkeys(n for n in names if n))
