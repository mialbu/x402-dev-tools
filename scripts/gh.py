"""Small helpers around the `gh` CLI shared by the workflow scripts."""
import json
import os
import pathlib
import subprocess
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
MAINTAINERS = ("OWNER", "MEMBER", "COLLABORATOR")
# Only comments written by this account count as the workflows' own state.
BOT = os.environ.get("BOT_LOGIN", "github-actions[bot]")
# Marks the workflows' comment on a request that a maintainer declined by closing its pull request.
DECLINED_ON_PULL = "<!-- declined-on-pull-request -->"


def gh(*args):
    """Run a `gh` command and return what it printed. Raises if the command fails."""
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True, cwd=ROOT).stdout


def run(*command):
    """Run a command in the repository, with its output going to the workflow log. Raises if it fails."""
    subprocess.run(command, check=True, cwd=ROOT)


def repo():
    """This repository as `owner/name`."""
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
    """Close the workflows' pull request for the branch, if there is one, and delete the branch."""
    for number in open_pull_requests(branch):
        run("gh", "pr", "close", str(number), "--delete-branch", "--comment", comment)


def git_data(method, path, payload):
    """Write to GitHub's Git database and return the SHA of the object that was written."""
    result = subprocess.run(["gh", "api", "-X", method, f"repos/{repo()}/git/{path}", "--input", "-"],
                            input=json.dumps(payload), capture_output=True, text=True, cwd=ROOT)
    if result.returncode:
        raise RuntimeError(f"{method} git/{path}: {result.stderr.strip()}")
    answer = json.loads(result.stdout)
    return answer.get("sha") or answer["object"]["sha"]


def commit_file(branch, path, content, message):
    """Point the branch at one new commit on top of the checked-out one, and return that commit.

    The commit writes the file, or deletes it if `content` is None. It is created through
    the API because GitHub then signs it: `main` only accepts signed commits, and
    `git commit` in a workflow has no key. Naming an author here would leave it unsigned.
    """
    def checked_out(revision):
        return subprocess.run(["git", "rev-parse", revision], capture_output=True, text=True, check=True, cwd=ROOT).stdout.strip()

    change = {"path": path, "mode": "100644", "type": "blob"}
    change |= {"sha": None} if content is None else {"content": content}
    tree = git_data("POST", "trees", {"base_tree": checked_out("HEAD^{tree}"), "tree": [change]})
    commit = git_data("POST", "commits", {"message": message, "tree": tree, "parents": [checked_out("HEAD")]})
    ref = f"refs/heads/{branch}"
    if any(found["ref"] == ref for found in paged(f"repos/{repo()}/git/matching-refs/heads/{branch}")):
        git_data("PATCH", ref, {"sha": commit, "force": True})
    else:
        git_data("POST", "refs", {"ref": ref, "sha": commit})
    return commit


def own_held_runs(runs, commit):
    """The held runs that belong to the commit the workflows just created in this repository.

    A branch-name filter also returns runs from forks. Approving those would release
    a stranger's code, so the repository and the exact commit both have to match.
    """
    return [run["id"] for run in runs
            if run.get("conclusion") == "action_required"
            and run.get("head_sha") == commit
            and (run.get("head_repository") or {}).get("full_name") == repo()]


def run_checks(branch, commit):
    """Release the checks for a pull request the workflows opened.

    GitHub holds the checks of a pull request opened with the workflow token until
    someone approves them. This tries to approve them; if that is refused, a
    maintainer approves them on the pull request with one click.
    """
    for _ in range(6):
        time.sleep(5)
        runs = json.loads(gh("api", f"repos/{repo()}/actions/runs?branch={branch}&event=pull_request&per_page=20",
                             "--jq", ".workflow_runs"))
        waiting = own_held_runs(runs, commit)
        if waiting:
            for run_id in waiting:
                result = subprocess.run(["gh", "api", "-X", "POST", f"repos/{repo()}/actions/runs/{run_id}/approve"],
                                        capture_output=True, text=True, cwd=ROOT)
                print(f"approve checks for {branch}: {'ok' if result.returncode == 0 else result.stderr.strip()}")
            return


def is_declined(events, author):
    """Whether a maintainer closed the request and no maintainer has reopened it since.

    `events` are the issue's close and reopen events, oldest first, as (event, actor) pairs.
    A close by the workflows or by the author is not a decision about the request, so it
    changes nothing: in particular, the workflows closing a declined request again, or
    the author closing and reopening it, does not lift the maintainer's decision.
    Anyone other than the author who can close or reopen an issue is a maintainer.
    """
    declined = False
    for event, actor in events:
        if actor in (BOT, author):
            continue
        declined = event == "closed"
    return declined


def declined_by_maintainer(issue, author):
    """Read the issue's history from GitHub and apply `is_declined`.

    When a maintainer closes the pull request instead, the workflows close the issue. Their
    comment about it counts as the maintainer's close.
    """
    history = [(event["created_at"], event["event"], (event["actor"] or {}).get("login", ""))
               for event in paged(f"repos/{repo()}/issues/{issue}/events?per_page=100")
               if event["event"] in ("closed", "reopened")]
    history += [(comment["created_at"], "closed", "a maintainer")
                for comment in paged(f"repos/{repo()}/issues/{issue}/comments?per_page=100")
                if comment["user"]["login"] == BOT and DECLINED_ON_PULL in comment["body"]]
    return is_declined([(event, actor) for _, event, actor in sorted(history)], author)


def mentions(entry):
    """The people to notify about a listing: the requester and up to two contacts."""
    names = [entry.get("requested_by"), *entry.get("contacts", [])]
    return " ".join(f"@{name}" for name in dict.fromkeys(n for n in names if n))
