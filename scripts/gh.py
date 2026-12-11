"""Small helpers around the `gh` CLI shared by the workflow scripts."""
import json
import os
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
MAINTAINERS = ("OWNER", "MEMBER", "COLLABORATOR")
# Only comments written by this account count as the workflows' own state.
BOT = os.environ.get("BOT_LOGIN", "github-actions[bot]")


def gh(*args):
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True, cwd=ROOT).stdout


def run(*command):
    subprocess.run(command, check=True, cwd=ROOT)


def repo():
    return os.environ.get("GH_REPO") or os.environ["GITHUB_REPOSITORY"]


def paged(path):
    """Every item of a list endpoint, across all pages."""
    return [json.loads(line) for line in gh("api", "--paginate", path, "--jq", ".[] | @json").splitlines()]


def open_issues(*labels):
    """Open issues that carry all the labels. The REST list is consistent right after a write."""
    issues = paged(f"repos/{repo()}/issues?state=open&per_page=100&labels={','.join(labels)}")
    return [issue for issue in issues if "pull_request" not in issue]


def find_comment(issue, marker):
    """The newest comment by the workflows on the issue that carries the hidden marker, or None."""
    found = [c for c in paged(f"repos/{repo()}/issues/{issue}/comments?per_page=100")
             if c["user"]["login"] == BOT and marker in c["body"]]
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
    """Numbers of the open pull requests from this repository's own branch, never from a fork."""
    owner = repo().split("/")[0]
    return [pull["number"] for pull in paged(f"repos/{repo()}/pulls?state=open&per_page=100&head={owner}:{branch}")]


def close_pull_requests(branch, comment):
    for number in open_pull_requests(branch):
        run("gh", "pr", "close", str(number), "--delete-branch", "--comment", comment)


def run_checks(branch):
    """Start the checks for a branch the workflows pushed. Pushes made with the workflow token do not start them."""
    run("gh", "workflow", "run", "ci.yml", "--ref", branch)


def mentions(entry):
    """The people to notify about a listing: the requester and up to two contacts."""
    names = [entry.get("requested_by"), *entry.get("contacts", [])]
    return " ".join(f"@{name}" for name in dict.fromkeys(n for n in names if n))
