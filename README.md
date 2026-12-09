# x402 developer tools

> **Draft.** This repository is a proposal for how third-party listings in the [x402 docs](https://docs.x402.org/dev-tools/overview) could be maintained. It is not an official x402 Foundation repository, and nothing here is in effect yet.

The source of the third-party SDKs, extensions, utilities and facilitators listed in the x402 documentation.

## How it works

1. **Request.** Open a [listing request](../../issues/new/choose). There is one form for tools and one for facilitators.
2. **Check.** A workflow checks the request against the [listing criteria](CRITERIA.md) and comments with the result. If something is missing, edit the issue and it runs again.
3. **Listed.** When the request passes, the workflow opens a pull request that adds the entry. A maintainer of this repository merges it.
4. **Published.** The tables in the x402 docs are generated from this repository.
5. **Kept current.** Every month the same checks run on all listings. A listing that stops meeting the criteria gets a notice and is removed after 30 days if nothing changes.

Some listed tools are marked as **featured**. That is a judgement by a small allowlist of people and is the only part of the process that is not a check. See [Featured tools](CRITERIA.md#featured-tools).

## Layout

| Path | Purpose |
|---|---|
| [`CRITERIA.md`](CRITERIA.md) | What qualifies a tool, when it is removed, how the criteria change |
| `tools/` | One file per listed tool |
| [`featured.json`](featured.json) | The featured tools, with who added them and why |
| `templates/` | The docs pages the tables are rendered into |
| `scripts/check.py` | The criteria checks |
| `scripts/generate.py` | Renders the docs pages |
| `.github/` | Request forms and workflows |

## Running the checks locally

```bash
python3 scripts/check.py                 # structure only
python3 scripts/check.py --live          # also links, repositories and /supported
python3 scripts/generate.py --out dist   # render the docs pages
```

No dependencies beyond Python 3.
