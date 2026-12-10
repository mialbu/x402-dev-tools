#!/usr/bin/env python3
"""Check listings against CRITERIA.md.

Usage:
  check.py                      structural checks on every file in tools/
  check.py --live               also run the network checks
  check.py --live FILE...       check only the given entry files
  check.py --json REPORT ...    also write the results as JSON
  check.py --format-only        exit 1 only for malformed or duplicate entries

Exit code 1 if any entry fails. Each finding names the criterion it belongs to.
Set GITHUB_TOKEN to raise the GitHub API rate limit.
"""
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
TABLES = ("sdks", "interoperable-extensions", "utilities", "facilitators")
OSI_LICENSES = {
    "0BSD", "AGPL-3.0", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "BSL-1.0", "EPL-2.0", "GPL-2.0",
    "GPL-3.0", "ISC", "LGPL-2.1", "LGPL-3.0", "MIT", "MIT-0", "MPL-2.0", "Unlicense", "Zlib",
}
PRICE = re.compile(r"[$€£]\s?\d|\b\d+(\.\d+)?\s?(USD|USDC|EUR)\b")
GITHUB_REPO = re.compile(r"^https://github\.com/([^/]+)/([^/#?]+?)(?:\.git)?/?$")
ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
USERNAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
REGISTRY_API = re.compile(r"^https://www\.npmjs\.com/package/(.+?)/?$")


def http(url, token=None, accept=None):
    """Return (status, body). Retries transient failures."""
    headers = {"User-Agent": "x402-dev-tools-check"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if accept:
        headers["Accept"] = accept
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            if error.code < 500 and error.code != 429:
                return error.code, b""
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(2 * (attempt + 1))
    return 0, b""


def github(path):
    status, body = http(f"https://api.github.com/{path}", os.environ.get("GITHUB_TOKEN"), "application/vnd.github+json")
    return status, (json.loads(body) if body else None)


def structural(entry, path, others, legacy):
    """Checks that need no network.

    `path` is the entry's file when it is a listing in tools/, or None for a request.
    `others` are the listed entries it is compared with. `legacy` is true for a listing
    that was migrated before the criteria existed and lacks the fields a request must carry.
    """
    problems = []

    def fail(criterion, message):
        problems.append((criterion, message))

    for field in ("id", "name", "table", "url", "description"):
        if not entry.get(field):
            fail("format", f"missing `{field}`")
    if problems:
        return problems
    if not ID.match(entry["id"]) or (path and path.stem != entry["id"]):
        fail("format", "`id` must be lowercase words joined by hyphens and match the file name")
    if entry["table"] not in TABLES:
        fail("format", f"`table` must be one of {', '.join(TABLES)}")
        return problems
    if "\n" in entry["description"] or PRICE.search(entry["description"]):
        fail("description", "the description is one sentence without prices")
    people = [entry["requested_by"]] if entry.get("requested_by") else []
    people += entry.get("contacts", [])
    if len(entry.get("contacts", [])) > 2 or not all(isinstance(p, str) and USERNAME.match(p) for p in people):
        fail("format", "contacts are at most two GitHub usernames")

    if entry["table"] == "facilitators":
        for field in ("supported_url", "api_docs_url"):
            if not entry.get(field) and not legacy:
                fail("facilitator", f"missing `{field}`")
    else:
        if not entry.get("repository"):
            fail("open-source", "the row links the tool's repository")
        if entry.get("depends_on_vendor_service") is True:
            fail("open-source", "the request confirms that the tool does not call a service operated by its vendor")
        if not entry.get("evidence") and not legacy:
            fail("integration", "the request cites the file where the tool integrates with x402")

    for other in others:
        same_repo = entry.get("repository") and entry.get("repository") == other.get("repository")
        same_endpoint = entry.get("supported_url") and entry.get("supported_url") == other.get("supported_url")
        same_name = other["name"].lower() == entry["name"].lower()
        if other["id"] == entry["id"] or same_name or same_repo or same_endpoint:
            fail("one-row", f"the same package or service is already listed as `{other['id']}`")
    return problems


def live(entry):
    """Checks that call out to the network."""
    problems = []

    def fail(criterion, message):
        problems.append((criterion, message))

    urls = {entry["url"]} | {link["url"] for link in entry.get("links", [])}
    urls |= {entry[key] for key in ("api_docs_url", "supported_url") if entry.get(key)}
    for url in sorted(urls):
        status, _ = http(REGISTRY_API.sub(r"https://registry.npmjs.org/\1", url))
        # 401, 403 and 429 mean the site refuses automated clients, not that the page is gone.
        if status in (0, 404, 410) or status >= 500:
            fail("links", f"{url} does not resolve (status {status or 'none'})")

    if entry["table"] == "facilitators":
        if entry.get("supported_url"):
            status, body = http(entry["supported_url"])
            try:
                kinds = json.loads(body).get("kinds", []) if status == 200 else None
            except (ValueError, AttributeError):
                kinds = None
            # Only what the reference SDK needs to use a facilitator: a protocol v2 kind with a scheme and a network.
            usable = lambda kind: (isinstance(kind, dict) and kind.get("x402Version") == 2
                                   and isinstance(kind.get("scheme"), str) and isinstance(kind.get("network"), str))
            if not isinstance(kinds, list):
                fail("facilitator", "`/supported` is publicly reachable and returns a valid response")
            elif not any(usable(kind) for kind in kinds):
                fail("facilitator", "`/supported` lists no protocol v2 kind with a scheme and a network")
        return problems

    match = GITHUB_REPO.match(entry.get("repository") or "")
    if not match:
        fail("open-source", "the repository must be a public GitHub repository for the automated checks")
        return problems
    owner, name = match.groups()
    status, repo = github(f"repos/{owner}/{name}")
    if status != 200 or repo.get("private"):
        fail("open-source", f"the repository {owner}/{name} is not publicly reachable")
        return problems
    license_id = (repo.get("license") or {}).get("spdx_id")
    if license_id not in OSI_LICENSES:
        fail("open-source", f"the repository has no recognised open-source license (found: {license_id or 'none'})")
    if repo.get("archived"):
        fail("maintained", "the repository is archived")
    evidence = entry.get("evidence")
    if evidence:
        status, content = http(
            f"https://raw.githubusercontent.com/{owner}/{name}/{repo['default_branch']}/{evidence['path']}"
        )
        if status != 200 or evidence["pattern"] not in content.decode("utf-8", "replace"):
            fail("integration", f"`{evidence['path']}` no longer contains `{evidence['pattern']}`")
    return problems


def main(argv):
    run_live = "--live" in argv
    report_path = argv[argv.index("--json") + 1] if "--json" in argv else None
    files = [pathlib.Path(a) for a in argv if a.endswith(".json") and a != report_path]
    listed = {p: json.loads(p.read_text()) for p in sorted((ROOT / "tools").glob("*.json"))}
    targets = {p: json.loads(p.read_text()) for p in files} if files else listed

    report = {}
    listed_by_id = {entry["id"]: entry for entry in listed.values() if entry.get("id")}
    for path, entry in targets.items():
        # A file in tools/ is a listing and may update its own entry. Anything else is a
        # request, which must not reuse the id of an existing listing.
        is_listing = path.parent.name == "tools"
        others = [e for e in listed.values() if not (is_listing and e.get("id") == entry.get("id"))]
        legacy = is_listing and listed_by_id.get(entry.get("id"), {}).get("migrated", False) and entry.get("migrated", False)
        problems = structural(entry, path if is_listing else None, others, legacy)
        if run_live and not any(c == "format" for c, _ in problems):
            problems += live(entry)
        report[entry.get("id", path.stem)] = [{"criterion": c, "message": m} for c, m in problems]

    for entry_id, problems in report.items():
        for problem in problems:
            print(f"{entry_id}: [{problem['criterion']}] {problem['message']}")
    failed = sum(1 for problems in report.values() if problems)
    print(f"{len(report) - failed} of {len(report)} entries meet the checked criteria")
    if report_path:
        pathlib.Path(report_path).write_text(json.dumps(report, indent=2) + "\n")
    if "--format-only" in argv:
        return 1 if any(p["criterion"] in ("format", "one-row") for problems in report.values() for p in problems) else 0
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
