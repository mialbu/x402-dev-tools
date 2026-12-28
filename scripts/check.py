#!/usr/bin/env python3
"""Check listings against CRITERIA.md.

Usage:
  check.py                      structural checks on every file in tools/
  check.py --live               also run the network checks
  check.py --live FILE...       check only the given listings (files in tools/)
  check.py --live --request FILE  check a request: an entry that is not a listing yet
  check.py --json REPORT ...    also write the results as JSON
  check.py --format-only        exit 1 only for malformed or duplicate entries

How it is organised:
  - `structural(...)` runs the checks that only look at the entry itself.
  - `live(...)` runs the checks that fetch something: links, the repository, `/supported`.
  - `check_entry(...)` runs both for one entry and never raises.
  - `main(...)` runs it for the chosen entries and prints one line per finding.

Every finding is a pair of a criterion and a message. The criterion `check-error`
means the check itself could not be completed; it says nothing about the listing.

Set GITHUB_TOKEN to raise the GitHub API rate limit.
"""
import json
import os
import pathlib
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent

# The tables a listing can be in. Each maps to one table in the docs.
TABLES = ("sdks", "interoperable-extensions", "utilities", "facilitators")

# License identifiers, as GitHub reports them, that count as open source.
OSI_LICENSES = {
    "0BSD", "AFL-3.0", "AGPL-3.0", "Apache-2.0", "Artistic-2.0", "BlueOak-1.0.0", "BSD-2-Clause", "BSD-3-Clause",
    "BSD-3-Clause-Clear", "BSL-1.0", "ECL-2.0", "EPL-1.0", "EPL-2.0", "EUPL-1.2", "GPL-2.0", "GPL-3.0", "ISC",
    "LGPL-2.1", "LGPL-3.0", "MIT", "MIT-0", "MPL-2.0", "MulanPSL-2.0", "NCSA", "OSL-3.0", "PostgreSQL",
    "Unlicense", "UPL-1.0", "Zlib",
}

# A price is a currency symbol before a number, or a small number next to a currency name.
# Larger numbers before a currency are usually identifiers, as in "EIP-3009 USDC" or "Base 8453 USDC".
CURRENCY = r"(?:USD|USDC|USDT|EUR)"
PRICE = re.compile(rf"[$€£]\s?\d|(?<![\w.-])\d{{1,3}}(?:\.\d+)?\s?{CURRENCY}\b|\b{CURRENCY}\s?\d")

GITHUB_REPO = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?")
ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
USERNAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
URL = re.compile(r"https://[A-Za-z0-9._~:/?#@!$&'*+,;=%-]+")
# npm's website refuses automated clients, so package pages are checked through its registry.
NPM_PAGE = re.compile(r"^https://www\.npmjs\.com/package/(.+?)/?$")

# Characters that would break a Markdown table cell or inject markup into a rendered page.
UNSAFE_TEXT = re.compile(r"[|<>{}\r\n]")
# Brackets could close the link a name or a label sits in.
BRACKETS = re.compile(r"[\[\]]")
# Evidence has to be code, not a document that merely mentions x402.
PROSE = (".md", ".mdx", ".txt", ".rst")

MAX_NAME, MAX_DESCRIPTION, MAX_LABEL, MAX_LINKS = 60, 400, 30, 6
MIN_PATTERN, MAX_PATTERN = 6, 200
MAX_BODY = 2_000_000                                        # bytes read from one response
REQUEST_SECONDS = 30                                        # total time for one address
RUN_SECONDS = int(os.environ.get("RUN_SECONDS", "2400"))    # total time for one run


class CheckError(Exception):
    """The check could not be completed, for a reason unrelated to the listing."""


# --- Fetching -------------------------------------------------------------------------------

def http(url, token=None, accept="text/html,application/json;q=0.9,*/*;q=0.8"):
    """Return (status, body). Status 0 means no answer. Never raises, and never waits longer than the limit."""
    # The fetch runs in its own thread, because a server can also stall where the fetch itself
    # cannot look at the clock: while sending its headers, or through a chain of redirects.
    result = []
    worker = threading.Thread(target=lambda: result.append(fetch(url, token, accept)), daemon=True)
    worker.start()
    worker.join(REQUEST_SECONDS + 5)
    return result[0] if result else (0, b"")


def fetch(url, token, accept):
    """One address with up to three attempts, within REQUEST_SECONDS as far as the server lets it."""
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
            # Only server errors and rate limits are worth another try.
            if status < 500 and status != 429:
                return status, b""
        except Exception:  # noqa: BLE001 - a malformed URL or a network failure must not stop the run
            status = 0
        if time.monotonic() + 2 * (attempt + 1) > deadline:
            break
        time.sleep(2 * (attempt + 1))
    return status, b""


def github(path):
    """Call the GitHub API. A refusal or an outage is a CheckError, not a finding about the listing."""
    status, body = http(f"https://api.github.com/{path}", os.environ.get("GITHUB_TOKEN"), "application/vnd.github+json")
    if status in (0, 403, 429) or status >= 500:
        raise CheckError(f"the GitHub API did not answer (status {status or 'none'})")
    return status, (json.loads(body) if body else None)


# --- Small helpers --------------------------------------------------------------------------

def repository_key(url):
    """A repository address reduced to `owner/name`, so spelling variants compare equal."""
    if not isinstance(url, str):
        return ""
    match = GITHUB_REPO.fullmatch(url)
    return "/".join(match.groups()).lower() if match else url.lower().rstrip("/")


def endpoint_key(url):
    """An address reduced to host and path, so a trailing slash or a query does not hide a duplicate."""
    if not isinstance(url, str):
        return ""
    parts = urllib.parse.urlsplit(url)
    return f"{parts.netloc.lower()}{parts.path.rstrip('/')}"


def text_problem(value, limit):
    """True if the value is not one line of plain text within the limit."""
    return not isinstance(value, str) or not value.strip() or len(value) > limit or bool(UNSAFE_TEXT.search(value))


def evidence_path_ok(path):
    """A path inside the repository that points at code. It is URL-quoted before use."""
    if not isinstance(path, str) or not 0 < len(path) <= 300 or path.startswith("/") or "\\" in path:
        return False
    if any(ord(char) < 32 or ord(char) == 127 for char in path):
        return False
    segments = path.split("/")
    return "" not in segments and ".." not in segments and not path.lower().endswith(PROSE)


def usable_kind(kind):
    """What the reference SDK needs from an entry of `/supported`: protocol v2, a scheme and a network."""
    return (isinstance(kind, dict) and kind.get("x402Version") == 2
            and isinstance(kind.get("scheme"), str) and isinstance(kind.get("network"), str))


# --- Checks that only look at the entry -----------------------------------------------------

def check_text(entry, legacy):
    """The id, table, name and description."""
    problems = []
    if not ID.fullmatch(entry["id"]):
        problems.append(("format", "`id` must be lowercase words joined by hyphens"))
    if text_problem(entry["name"], MAX_NAME) or BRACKETS.search(entry["name"]):
        problems.append(("format", f"the name must be one line of at most {MAX_NAME} characters "
                                   "without `|`, `<`, `>`, `{`, `}`, `[` or `]`"))

    description = entry["description"]
    # Listings that were migrated from the docs may keep the links their descriptions already had.
    has_link = not legacy and ("](" in description or "://" in description)
    if text_problem(description, MAX_DESCRIPTION) or has_link:
        problems.append(("format", f"the description must be one line of at most {MAX_DESCRIPTION} characters "
                                   "without links, `|`, `<`, `>`, `{` or `}`"))
    elif PRICE.search(description):
        problems.append(("description", "the description must be one sentence without prices"))
    return problems


def check_links(entry):
    """Every address is https, and the link list is short and plainly labelled."""
    problems = []
    links = entry.get("links", [])
    if not isinstance(links, list):
        return [("format", f"there can be at most {MAX_LINKS} links, each with a short label")]

    urls = [entry["url"]] + [link.get("url") if isinstance(link, dict) else None for link in links]
    urls += [entry[key] for key in ("repository", "supported_url", "api_docs_url") if entry.get(key)]
    if not all(isinstance(url, str) and URL.fullmatch(url) for url in urls):
        problems.append(("format", "every link must be a complete `https://` address without spaces"))

    def label_ok(link):
        label = link.get("label") if isinstance(link, dict) else None
        return not text_problem(label, MAX_LABEL) and not BRACKETS.search(label)

    if len(links) > MAX_LINKS or not all(label_ok(link) for link in links):
        problems.append(("format", f"there can be at most {MAX_LINKS} links, each with a short label"))
    if any(text_problem(language, MAX_LABEL) for language in entry.get("languages", [])):
        problems.append(("format", "languages must be short names"))
    return problems


def check_people(entry, legacy):
    """The requester and the contacts are GitHub usernames; they are mentioned in notices."""
    # The form fills in the requester. An entry written by hand has to name one, or nobody hears about a notice.
    if not legacy and not entry.get("requested_by"):
        return [("format", "`requested_by` must be the GitHub username of the person requesting the listing")]
    contacts = entry.get("contacts", [])
    people = contacts + ([entry["requested_by"]] if entry.get("requested_by") else [])
    if len(contacts) > 2 or not all(isinstance(person, str) and USERNAME.fullmatch(person) for person in people):
        return [("format", "there can be at most two contacts, and they and the requester must be GitHub usernames")]
    return []


def check_facilitator_fields(entry, legacy):
    """A facilitator request names its `/supported` address and its API documentation."""
    if legacy:
        return []
    return [("facilitator", f"missing `{field}`") for field in ("supported_url", "api_docs_url") if not entry.get(field)]


def check_tool_fields(entry, legacy):
    """A tool links its repository, confirms it needs no vendor service, and cites its x402 integration."""
    problems = []
    if not entry.get("repository"):
        problems.append(("open-source", "the listing must link the tool's repository"))
    # The confirmation cannot be verified. It has to be given explicitly, also in a hand-written entry.
    if not legacy and entry.get("depends_on_vendor_service") is not False:
        problems.append(("open-source", "the tool must do its job without a service operated by its vendor; to confirm that, tick the box in the form, "
                                        "or set `depends_on_vendor_service` to `false` in a pull request"))

    evidence = entry.get("evidence")
    if evidence is None and legacy:
        return problems
    path_ok = isinstance(evidence, dict) and evidence_path_ok(evidence.get("path"))
    pattern = evidence.get("pattern") if isinstance(evidence, dict) else None
    pattern_ok = (isinstance(pattern, str) and MIN_PATTERN <= len(pattern.strip()) <= MAX_PATTERN
                  and not re.search(r"[`\r\n]", pattern))
    if not path_ok or not pattern_ok:
        problems.append(("integration", "the request must cite a code file in the repository (not a README or other text file) "
                                        f"and a piece of its code, {MIN_PATTERN} to {MAX_PATTERN} characters on one line, "
                                        "that shows the x402 integration"))
    return problems


def check_unique(entry, others):
    """The same package or service has one row: no shared id, name, repository or `/supported` address."""
    for other in others:
        same_repo = entry.get("repository") and repository_key(entry["repository"]) == repository_key(other.get("repository"))
        same_endpoint = (entry.get("supported_url")
                         and endpoint_key(entry["supported_url"]) == endpoint_key(other.get("supported_url")))
        same_name = other["name"].lower() == entry["name"].lower()
        if other["id"] == entry["id"] or same_name or same_repo or same_endpoint:
            return [("one-row", f"the same package or service is already listed as `{other['id']}`")]
    return []


def structural(entry, path, others, legacy):
    """Checks that need no network.

    `path` is the entry's file when it is a listing in tools/, or None for a request.
    `others` are the listed entries it is compared with. `legacy` is true for a listing
    that was migrated before the criteria existed and lacks the fields a request must carry.
    """
    # Without these as text, nothing else can be checked.
    missing = [field for field in ("id", "name", "table", "url", "description")
               if not isinstance(entry.get(field), str) or not entry[field]]
    if missing:
        return [("format", f"`{field}` is missing or not text") for field in missing]
    if entry["table"] not in TABLES:
        return [("format", f"`table` must be one of {', '.join(TABLES)}")]

    problems = []
    if path and path.stem != entry["id"]:
        problems.append(("format", "`id` must match the file name"))
    problems += check_text(entry, legacy)
    problems += check_links(entry)
    problems += check_people(entry, legacy)
    if entry["table"] == "facilitators":
        problems += check_facilitator_fields(entry, legacy)
    else:
        problems += check_tool_fields(entry, legacy)
    problems += check_unique(entry, others)
    return problems


# --- Checks that fetch something ------------------------------------------------------------

def check_links_resolve(entry):
    """Every address in the row answers."""
    urls = {entry["url"]} | {link["url"] for link in entry.get("links", [])}
    urls |= {entry[key] for key in ("api_docs_url", "supported_url") if entry.get(key)}
    problems = []
    for url in sorted(urls):
        status, _ = http(NPM_PAGE.sub(r"https://registry.npmjs.org/\1", url))
        # 401, 403 and 429 mean the site refuses automated clients, not that the page is gone.
        if status in (0, 404, 410) or status >= 500:
            problems.append(("links", f"{url} does not resolve (status {status or 'none'})"))
    return problems


def check_supported(entry):
    """`/supported` answers publicly and offers something the reference SDK can use."""
    if not entry.get("supported_url"):
        return []        # a migrated facilitator without the address on file
    status, body = http(entry["supported_url"])
    try:
        kinds = json.loads(body).get("kinds", []) if status == 200 else None
    except (ValueError, AttributeError):
        kinds = None
    if not isinstance(kinds, list):
        return [("facilitator", "`/supported` could not be reached publicly or did not return a valid response")]
    if not any(usable_kind(kind) for kind in kinds):
        return [("facilitator", "`/supported` lists no protocol v2 kind with a scheme and a network")]
    return []


def check_repository(entry):
    """The repository is public, open source and not archived, and still contains the cited code."""
    match = GITHUB_REPO.fullmatch(entry.get("repository") or "")
    if not match:
        return [("open-source", "the repository must be a public GitHub repository for the automated checks")]
    owner, name = match.groups()
    status, repo = github(f"repos/{owner}/{name}")
    if status != 200 or repo.get("private"):
        return [("open-source", f"the repository {owner}/{name} is not publicly reachable")]

    problems = []
    license_id = (repo.get("license") or {}).get("spdx_id")
    if license_id not in OSI_LICENSES:
        problems.append(("open-source", f"the repository has no recognised open-source license (found: {license_id or 'none'})"))
    if repo.get("archived"):
        problems.append(("maintained", "the repository is archived"))

    evidence = entry.get("evidence")
    if evidence:
        branch = urllib.parse.quote(repo["default_branch"], safe="")
        file_path = urllib.parse.quote(evidence["path"], safe="/")
        status, content = http(f"https://raw.githubusercontent.com/{owner}/{name}/{branch}/{file_path}")
        if status != 200:
            problems.append(("integration", "the cited file could not be read; check that the path exists on the repository's default branch"))
        elif evidence["pattern"] not in content.decode("utf-8", "replace"):
            problems.append(("integration", "the cited file does not contain the cited text"))
    return problems


def live(entry):
    """Checks that call out to the network."""
    problems = check_links_resolve(entry)
    problems += check_supported(entry) if entry["table"] == "facilitators" else check_repository(entry)
    return problems


# --- Running the checks ---------------------------------------------------------------------

def check_entry(path, entry, listed, run_live, is_listing=True):
    """All findings for one entry. A failure of the check itself becomes a `check-error` finding.

    `is_listing` says what the entry is: a listing (a file in tools/) may update its own
    entry, while a request must not reuse the id of an existing listing.
    """
    try:
        others = [e for e in listed if not (is_listing and e.get("id") == entry.get("id"))]
        # `migrated` only counts if the listing on record carries it, so a new entry cannot claim it.
        on_record = next((e for e in listed if e.get("id") == entry.get("id")), {})
        legacy = bool(is_listing and on_record.get("migrated") and entry.get("migrated"))

        problems = structural(entry, path if is_listing else None, others, legacy)
        # A malformed entry is not fetched: its addresses cannot be trusted to be addresses.
        if run_live and not any(criterion == "format" for criterion, _ in problems):
            problems += live(entry)
        return problems
    except CheckError as error:
        return [("check-error", str(error))]
    except Exception as error:  # noqa: BLE001 - one broken entry must not stop the others
        return [("check-error", f"the check could not be completed ({type(error).__name__})")]


def load(path):
    """Read an entry file. Anything that is not a JSON object becomes an empty entry, which fails the format check."""
    try:
        entry = json.loads(path.read_text())
        return entry if isinstance(entry, dict) else {}
    except (OSError, ValueError):
        return {}


def main(argv):
    run_live = "--live" in argv
    is_listing = "--request" not in argv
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
            problems = check_entry(path, entry, known, run_live, is_listing)
        entry_id = entry["id"] if isinstance(entry.get("id"), str) else path.stem
        report[entry_id] = [{"criterion": c, "message": m} for c, m in problems]

    for entry_id, problems in report.items():
        for problem in problems:
            print(f"{entry_id}: [{problem['criterion']}] {problem['message']}")
    failed = sum(1 for problems in report.values() if problems)
    print(f"{len(report) - failed} of {len(report)} entries meet the checked criteria")
    if report_path:
        pathlib.Path(report_path).write_text(json.dumps(report, indent=2) + "\n")

    if "--format-only" in argv:
        # Used on every push: only what makes the data unusable blocks, not a criterion a listing fails.
        blocking = ("format", "one-row", "check-error")
        return 1 if any(p["criterion"] in blocking for problems in report.values() for p in problems) else 0
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
