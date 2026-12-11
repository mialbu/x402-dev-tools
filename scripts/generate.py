#!/usr/bin/env python3
"""Render the listing tables from tools/*.json.

Usage: generate.py [--out DIR | --check DOCS_DIR]

Without arguments, prints the tables as Markdown. With --out, renders the pages
in templates/ into DIR. With --check, compares the rows against the tables in
an x402 docs/dev-tools directory and reports rows that exist on only one side.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TABLES = {
    "sdks": "Third-Party SDKs",
    "interoperable-extensions": "Interoperable x402 extensions",
    "utilities": "Third-party utilities",
    "facilitators": "Facilitators",
}


def load():
    """Every listing in tools/."""
    return [json.loads(p.read_text()) for p in sorted((ROOT / "tools").glob("*.json"))]


def text(value):
    """Link text with brackets escaped, so it cannot close the link it sits in."""
    return value.replace("[", "\\[").replace("]", "\\]")


def row(tool):
    """One table row. Facilitators have two columns, every other table four."""
    name = f"[{text(tool['name'])}]({tool['url']})"
    if tool["table"] == "facilitators":
        return f"| {name} | {tool['description']} |"
    links = " · ".join(f"[{text(link['label'])}]({link['url']})" for link in tool["links"])
    return f"| {name} | {tool['description']} | {', '.join(tool['languages'])} | {links} |"


def table(key, tools):
    """The Markdown table for one table key, sorted by name."""
    rows = sorted((t for t in tools if t["table"] == key), key=lambda t: t["name"].lower())
    if key == "facilitators":
        header = "| Name | Description |\n| ---- | ----------- |"
    else:
        header = "| Name | Description | Languages | Links |\n| ---- | ----------- | --------- | ----- |"
    return "\n".join([header, *(row(t) for t in rows)])


def render(tools):
    """All tables, each under its heading."""
    return "\n\n".join(f"## {title}\n\n{table(key, tools)}" for key, title in TABLES.items())


def write_pages(out_dir, tools):
    """Copy the pages in templates/ to out_dir, replacing each `{{table:<key>}}` marker with its table."""
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for template in sorted((ROOT / "templates").glob("*.md")):
        text = re.sub(r"\{\{table:([a-z-]+)\}\}", lambda m: table(m.group(1), tools), template.read_text())
        (out / template.name).write_text(text)


def normalise(line):
    """A table row with spacing and link separators evened out, so rows can be compared as text."""
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    cells = [re.sub(r"\s*[·,]\s*(?=\[)", " · ", c) for c in cells]
    return " | ".join(cells)


def check(docs_dir, tools):
    """Compare the generated rows with the rows in the docs pages. Used once, to verify the migration."""
    current = set()
    for page in ("third-party-sdks.md", "third-party-extensions.md", "facilitators.md"):
        for line in (pathlib.Path(docs_dir) / page).read_text().splitlines():
            if line.startswith("| ["):
                current.add(normalise(line))
    generated = {normalise(row(t)) for t in tools}
    for line in sorted(current - generated):
        print("only in docs:  ", line[:110])
    for line in sorted(generated - current):
        print("only in data:  ", line[:110])
    print(f"{len(current & generated)} of {len(current)} docs rows reproduced")
    return 0 if current == generated else 1


if __name__ == "__main__":
    all_tools = load()
    if len(sys.argv) == 3 and sys.argv[1] == "--check":
        sys.exit(check(sys.argv[2], all_tools))
    if len(sys.argv) == 3 and sys.argv[1] == "--out":
        write_pages(sys.argv[2], all_tools)
    else:
        print(render(all_tools))
