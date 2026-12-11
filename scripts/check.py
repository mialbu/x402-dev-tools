#!/usr/bin/env python3
"""Check listings against CRITERIA.md.

Usage:
  check.py                      structural checks on every file in tools/
  check.py --live               also run the network checks
  check.py --live FILE...       check only the given entry files
  check.py --json REPORT ...    also write the results as JSON
  check.py --format-only        exit 1 only for malformed or duplicate entries

Exit code 1 if any entry fails. Each finding names the criterion it belongs to.
A finding with the criterion `check-error` means the check itself could not be
completed; it says nothing about the listing.
Set GITHUB_TOKEN to raise the GitHub API rate limit.
"""
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
TABLES = ("sdks", "interoperable-extensions", "utilities", "facilitators")
OSI_LICENSES = {
    "0BSD", "AFL-3.0", "AGPL-3.0", "Apache-2.0", "Artistic-2.0", "BlueOak-1.0.0", "BSD-2-Clause", "BSD-3-Clause",
    "BSD-3-Clause-Clear", "BSL-1.0", "ECL-2.0", "EPL-1.0", "EPL-2.0", "EUPL-1.2", "GPL-2.0", "GPL-3.0", "ISC",
    "LGPL-2.1", "LGPL-3.0", "MIT", "MIT-0", "MPL-2.0", "MulanPSL-2.0", "NCSA", "OSL-3.0", "PostgreSQL",
    "Unlicense", "UPL-1.0", "Zlib",
}
CURRENCY = r"(?:USD|USDC|USDT|EUR)"
PRICE = re.compile(rf"[$€£]\s?\d|(?<![\w.-])\d{{1,3}}(?:\.\d+)?\s?{CURRENCY}\b|\b{CURRENCY}\s?\d")
GITHUB_REPO = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?")
ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
USERNAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
URL = re.compile(r"https://[A-Za-z0-9._~:/?#@!$&'*+,;=%-]+")
# Evidence has to be code, not a document that merely mentions x402.
PROSE = (".md", ".mdx", ".txt", ".rst")
REGISTRY_API = re.compile(r"^https://www\.npmjs\.com/package/(.+?)/?$")
# Characters that would break a Markdown table cell or inject markup into a rendered page.
UNSAFE_TEXT = re.compile(r"[|<>{}\r\n]")
MAX_NAME, MAX_DESCRIPTION, MAX_LINKS, MAX_PATTERN = 60, 400, 6, 200
MIN_PATTERN = 6
MAX_BODY = 2_000_000
REQUEST_SECONDS = 30
RUN_SECONDS = int(os.environ.get("RUN_SECONDS", "2400"))


class CheckError(Exception):
    """The check could not be completed, for a reason unrelated to the listing."""


def http(url, token=None, accept="text/html,application/json;q=0.9,*/*;q=0.8"):
    """Return (status, body). Status 0 means no answer. Never raises."""
    headers = {"User-Agent": "x402-tools-check", "Accept": accept}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    status = 0
    deadline = time.monotonic() + REQUEST_SECONDS
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10) as response:
                body = b""
                # Read in pieces, so a response that trickles in cannot hold the run past the deadline.
                while len(body) < MAX_BODY:
                    if time.monotonic() > deadline:
                        return 0, b""
                    piece = response.read1(65536)
                    if not piece:
                        break
                    body += piece
                return response.status, body
        except urllib.error.HTTPError as error:
            status = error.code
            if status < 500 and status != 429:
                return status, b""
        except Exception:  # noqa: BLE001 - a malformed URL or a network failure must not stop the run
            status = 0
        if time.monotonic() + 2 * (attempt + 1) > deadline:
            break
        time.sleep(2 * (attempt + 1))
    return status, b""


def github(path):
    status, body = http(f"https://api.github.com/{path}", os.environ.get("GITHUB_TOKEN"), "application/vnd.github+json")
    if status in (0, 403, 429) or status >= 500:
        raise CheckError(f"the GitHub API did not answer (status {status or 'none'})")
    return status, (json.loads(body) if body else None)


def repository_key(url):
    match = GITHUB_REPO.fullmatch(url or "")
    return "/".join(match.groups()).lower() if match else (url or "").lower().rstrip("/")


def endpoint_key(url):
    parts = urllib.parse.urlsplit(url or "")
    return f"{parts.netloc.lower()}{parts.path.rstrip('/')}"


def text_problem(value, limit):
    return not isinstance(value, str) or not value.strip() or len(value) > limit or UNSAFE_TEXT.search(value)


def evidence_path_ok(path):
    """A path inside the repository that points at code. It is URL-quoted before use."""
    if not isinstance(path, str) or not 0 < len(path) <= 300 or path.startswith("/") or "\\" in path:
        return False
    if any(ord(char) < 32 or ord(char) == 127 for char in path):
        return False
    segments = path.split("/")
    return "" not in segments and ".." not in segments and not path.lower().endswith(PROSE)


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
        if not isinstance(entry.get(field), str) or not entry[field]:
            fail("format", f"`{field}` is missing or not text")
    if problems:
        return problems
    if not isinstance(entry["id"], str) or not ID.fullmatch(entry["id"]) or (path and path.stem != entry["id"]):
        fail("format", "`id` must be lowercase words joined by hyphens and match the file name")
    if entry["table"] not in TABLES:
        fail("format", f"`table` must be one of {', '.join(TABLES)}")
        return problems
    if text_problem(entry["name"], MAX_NAME) or re.search(r"[\[\]]", entry["name"]):
        fail("format", f"the name is one line of at most {MAX_NAME} characters without `|`, `<`, `>`, `{{`, `}}`, `[` or `]`")
    # Listings that were migrated from the docs may keep the links their descriptions already had.
    if text_problem(entry["description"], MAX_DESCRIPTION) or ("](" in entry["description"] and not legacy):
        fail("format", f"the description is one line of at most {MAX_DESCRIPTION} characters without links, `|`, `<`, `>`, `{{` or `}}`")
    elif PRICE.search(entry["description"]):
        fail("description", "the description is one sentence without prices")

    links = entry.get("links", [])
    urls = [entry["url"], *(link.get("url") for link in links if isinstance(link, dict))] if isinstance(links, list) else [None]
    urls += [entry[key] for key in ("repository", "supported_url", "api_docs_url") if entry.get(key)]
    if not all(isinstance(url, str) and URL.fullmatch(url) for url in urls):
        fail("format", "every link is a complete `https://` address without spaces")
    label_ok = lambda link: isinstance(link, dict) and not text_problem(link.get("label"), 30) and not re.search(r"[\[\]]", link["label"])
    if not isinstance(links, list) or len(links) > MAX_LINKS or not all(label_ok(link) for link in links):
        fail("format", f"at most {MAX_LINKS} links, each with a short label")
    if any(text_problem(language, 30) for language in entry.get("languages", [])):
        fail("format", "languages are short names")

    people = [entry["requested_by"]] if entry.get("requested_by") else []
    people += entry.get("contacts", [])
    if len(entry.get("contacts", [])) > 2 or not all(isinstance(p, str) and USERNAME.fullmatch(p) for p in people):
        fail("format", "contacts are at most two GitHub usernames")

    if entry["table"] == "facilitators":
        for field in ("supported_url", "api_docs_url"):
            if not entry.get(field) and not legacy:
                fail("facilitator", f"missing `{field}`")
    else:
        if not entry.get("repository"):
            fail("open-source", "the row links the tool's repository")
        if not legacy and entry.get("depends_on_vendor_service") is not False:
            fail("open-source", "the request confirms that the tool does not call a service operated by its vendor")
        evidence = entry.get("evidence")
        if evidence is not None or not legacy:
            path_ok = isinstance(evidence, dict) and evidence_path_ok(evidence.get("path"))
            pattern = evidence.get("pattern") if isinstance(evidence, dict) else None
            pattern_ok = isinstance(pattern, str) and MIN_PATTERN <= len(pattern.strip()) <= MAX_PATTERN \
                and not re.search(r"[`\r\n]", pattern)
            if not path_ok or not pattern_ok:
                fail("integration", "the request cites a code file in the repository (not a README or other text file) "
                                    f"and a piece of its code, {MIN_PATTERN} to {MAX_PATTERN} characters on one line, "
                                    "that shows the x402 integration")

    for other in others:
        same_repo = entry.get("repository") and repository_key(entry["repository"]) == repository_key(other.get("repository"))
        same_endpoint = entry.get("supported_url") and endpoint_key(entry["supported_url"]) == endpoint_key(other.get("supported_url"))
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

    match = GITHUB_REPO.fullmatch(entry.get("repository") or "")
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
        branch = urllib.parse.quote(repo["default_branch"], safe="")
        file_path = urllib.parse.quote(evidence["path"], safe="/")
        status, content = http(f"https://raw.githubusercontent.com/{owner}/{name}/{branch}/{file_path}")
        if status != 200 or evidence["pattern"] not in content.decode("utf-8", "replace"):
            fail("integration", "the cited file no longer contains the cited code")
    return problems


def check_entry(path, entry, listed, run_live):
    """All findings for one entry. A failure of the check itself becomes a `check-error` finding."""
    try:
        # A file in tools/ is a listing and may update its own entry. Anything else is a
        # request, which must not reuse the id of an existing listing.
        is_listing = path.parent.name == "tools"
        others = [e for e in listed if not (is_listing and e.get("id") == entry.get("id"))]
        on_record = next((e for e in listed if e.get("id") == entry.get("id")), {})
        legacy = bool(is_listing and on_record.get("migrated") and entry.get("migrated"))
        problems = structural(entry, path if is_listing else None, others, legacy)
        if run_live and not any(criterion == "format" for criterion, _ in problems):
            problems += live(entry)
        return problems
    except CheckError as error:
        return [("check-error", str(error))]
    except Exception as error:  # noqa: BLE001 - one broken entry must not stop the others
        return [("check-error", f"the check could not be completed ({type(error).__name__})")]


def load(path):
    try:
        entry = json.loads(path.read_text())
        return entry if isinstance(entry, dict) else {}
    except (OSError, ValueError):
        return {}


def main(argv):
    run_live = "--live" in argv
    report_path = argv[argv.index("--json") + 1] if "--json" in argv else None
    files = [pathlib.Path(a) for a in argv if a.endswith(".json") and a != report_path]
    listed = {p: load(p) for p in sorted((ROOT / "tools").glob("*.json"))}
    targets = {p: load(p) for p in files} if files else listed
    # A malformed listing is reported for itself, but must not break the comparison for the others.
    known = [entry for entry in listed.values() if isinstance(entry.get("id"), str) and isinstance(entry.get("name"), str)]

    report = {}
    started = time.monotonic()
    for path, entry in targets.items():
        if time.monotonic() - started > RUN_SECONDS:
            problems = [("check-error", "the run ran out of time before this listing was checked")]
        else:
            problems = check_entry(path, entry, known, run_live)
        report[entry.get("id") or path.stem] = [{"criterion": c, "message": m} for c, m in problems]

    for entry_id, problems in report.items():
        for problem in problems:
            print(f"{entry_id}: [{problem['criterion']}] {problem['message']}")
    failed = sum(1 for problems in report.values() if problems)
    print(f"{len(report) - failed} of {len(report)} entries meet the checked criteria")
    if report_path:
        pathlib.Path(report_path).write_text(json.dumps(report, indent=2) + "\n")
    if "--format-only" in argv:
        blocking = ("format", "one-row", "check-error")
        return 1 if any(p["criterion"] in blocking for problems in report.values() for p in problems) else 0
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
