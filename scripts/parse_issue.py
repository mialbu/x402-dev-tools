#!/usr/bin/env python3
"""Turn a listing request (the body of an issue opened from a request form) into an entry.

Usage: parse_issue.py BODY_FILE REQUEST_URL REQUESTER > entry.json

The body is untrusted input. It is only ever read as text here; nothing from it
is executed or used as a path except the `id`, which is reduced to [a-z0-9-].
"""
import json
import re
import sys

TABLES = {
    "Third-party SDK": "sdks",
    "Interoperable extension": "interoperable-extensions",
    "Utility": "utilities",
}


def sections(body):
    """The form's answers by field label. GitHub renders each field as `### Label` followed by the answer."""
    parts = re.split(r"^### (.+)$", body, flags=re.MULTILINE)
    found = {}
    for heading, value in zip(parts[1::2], parts[2::2]):
        value = value.strip()
        found[heading.strip()] = "" if value == "_No response_" else value
    return found


def items(value):
    """A list from an answer that separates its items by commas or line breaks."""
    return [item.strip() for item in re.split(r"[,\n]", value) if item.strip()]


def parse(body, request_url, requester):
    """Build the entry. Nothing is validated here; check.py judges the result."""
    fields = sections(body)
    name = fields.get("Name", "")
    entry = {
        "id": re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"),
        "name": name,
        # The facilitator form has no Table field. An unknown value stays unknown and fails the check.
        "table": "facilitators" if "URL of /supported" in fields else TABLES.get(fields.get("Table", ""), ""),
        "url": fields.get("Website or documentation", ""),
        "description": fields.get("Description", ""),
    }
    if entry["table"] == "facilitators":
        entry["supported_url"] = fields.get("URL of /supported", "")
        entry["api_docs_url"] = fields.get("API documentation for /verify and /settle", "")
    else:
        entry["languages"] = items(fields.get("Languages", ""))
        entry["repository"] = fields.get("Repository", "").rstrip("/")
        links = [{"label": "GitHub", "url": entry["repository"]}]
        for line in fields.get("Other links", "").splitlines():
            if not line.strip():
                continue
            # One link per line, as `Label: URL`. A bare URL gets a generic label.
            label, _, url = line.partition(":")
            if url.strip().startswith("//"):
                label, url = "Link", line
            links.append({"label": label.strip(), "url": url.strip()})
        entry["links"] = links
        entry["evidence"] = {
            "path": fields.get("File with the x402 integration", ""),
            "pattern": fields.get("Text in that file that shows it", ""),
        }
        # The form requires this box, but an issue can be edited or created without the form.
        entry["depends_on_vendor_service"] = not re.search(r"^- \[[xX]\] I confirm", fields.get("Vendor service", ""), re.MULTILINE)
    entry["request"] = request_url
    entry["requested_by"] = requester
    contacts = [name.lstrip("@") for name in items(fields.get("Additional contacts", ""))]
    if contacts:
        entry["contacts"] = contacts
    return entry


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as handle:
        print(json.dumps(parse(handle.read(), sys.argv[2], sys.argv[3]), indent=2, ensure_ascii=False))
