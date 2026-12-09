#!/usr/bin/env python3
"""Render the listing tables from tools/*.json and featured.json.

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
FEATURED_MARK = "★ "


def load():
    tools = [json.loads(p.read_text()) for p in sorted((ROOT / "tools").glob("*.json"))]
    featured_file = ROOT / "featured.json"
    featured = {f["id"] for f in json.loads(featured_file.read_text())} if featured_file.exists() else set()
    return tools, featured


def name_cell(tool, featured):
    mark = FEATURED_MARK if tool["id"] in featured else ""
    return f"{mark}[{tool['name']}]({tool['url']})"


def row(tool, featured):
    if tool["table"] == "facilitators":
        return f"| {name_cell(tool, featured)} | {tool['description']} |"
    links = " · ".join(f"[{link['label']}]({link['url']})" for link in tool["links"])
    return f"| {name_cell(tool, featured)} | {tool['description']} | {', '.join(tool['languages'])} | {links} |"


def table(key, tools, featured):
    rows = sorted((t for t in tools if t["table"] == key), key=lambda t: t["name"].lower())
    if key == "facilitators":
        header = "| Name | Description |\n| ---- | ----------- |"
    else:
        header = "| Name | Description | Languages | Links |\n| ---- | ----------- | --------- | ----- |"
    return "\n".join([header, *(row(t, featured) for t in rows)])


def render(tools, featured):
    return "\n\n".join(f"## {title}\n\n{table(key, tools, featured)}" for key, title in TABLES.items())


def write_pages(out_dir, tools, featured):
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for template in sorted((ROOT / "templates").glob("*.md")):
        text = re.sub(r"\{\{table:([a-z-]+)\}\}", lambda m: table(m.group(1), tools, featured), template.read_text())
        (out / template.name).write_text(text)


def normalise(line):
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    cells = [re.sub(r"\s*[·,]\s*(?=\[)", " · ", c) for c in cells]
    return " | ".join(cells)


def check(docs_dir, tools, featured):
    current = set()
    for page in ("third-party-sdks.md", "third-party-extensions.md", "facilitators.md"):
        for line in (pathlib.Path(docs_dir) / page).read_text().splitlines():
            if line.startswith("| ["):
                current.add(normalise(line))
    generated = {normalise(row(t, featured)) for t in tools}
    for line in sorted(current - generated):
        print("only in docs:  ", line[:110])
    for line in sorted(generated - current):
        print("only in data:  ", line[:110])
    print(f"{len(current & generated)} of {len(current)} docs rows reproduced")
    return 0 if current == generated else 1


if __name__ == "__main__":
    all_tools, featured_ids = load()
    if len(sys.argv) == 3 and sys.argv[1] == "--check":
        sys.exit(check(sys.argv[2], all_tools, featured_ids))
    if len(sys.argv) == 3 and sys.argv[1] == "--out":
        write_pages(sys.argv[2], all_tools, featured_ids)
    else:
        print(render(all_tools, featured_ids))
