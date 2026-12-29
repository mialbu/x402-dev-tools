# community-tools

The source of the third-party SDKs, extensions, utilities and facilitators listed in the [x402 documentation](https://docs.x402.org/dev-tools/overview).

## How it works

1. **Request.** Open a [listing request](../../issues/new/choose). There is one form for tools and one for facilitators.
2. **Check.** A workflow checks the request against the [listing criteria](CRITERIA.md) and comments with the result. To run it again, edit the issue, or comment `/check` if you fixed something outside of it. A request that has not passed for 7 days is closed; commenting `/check` on it reopens it and runs the check again.
3. **Listed.** When the request passes, the workflow opens a pull request that adds the entry. A maintainer of this repository merges it.
4. **Kept current.** Every week the same checks run on all listings.

Every tool passes the same criteria. There is no ranking between listed tools.

### Requests with `gh` or the API

The forms only work in the browser. Without one, open an issue whose text has the labels of the form's fields as headings and the answers below them, for example:

```markdown
### Name

My tool

### Table

Utility
```

The fields are in [`tool.yml`](.github/ISSUE_TEMPLATE/tool.yml) and [`facilitator.yml`](.github/ISSUE_TEMPLATE/facilitator.yml); use every required one, and copy the text of a required checkbox as `- [x] …`. The workflow recognises the request and adds the label.

## If a listing stops meeting the criteria

An issue in this repository names the failed criterion and mentions the requester and the contacts given in the request. A reminder follows before the removal is due, and after 14 days a pull request that removes the listing is opened.

- If the cause is outside this repository, such as a dead link or a missing license, fix it there.
- If the listing itself has to change, update it as described below.
- Then comment `/check` on the issue. It closes as soon as the listing passes.

## Declining a request

A maintainer declines a request by saying on its issue which criterion it does not meet and closing the issue. The workflow then closes the pull request. A request closed by a maintainer is not checked again, and `/check` does not reopen it. It stays declined until a maintainer reopens it.

## Approving a listing

Members of `@x402-foundation/community-tools` and `@x402-foundation/core` approve the pull requests that add or change listings. Nobody approves a listing they requested or for a tool they work on; another member reviews it. A member who does may lose the permission to approve listings.

The workflow cannot judge everything. Before approving, take a short look at the pages the listing links to:

- It works with x402 and does not only mention it.
- A tool does its job without a closed service of its vendor.
- Nothing is obviously deceptive, such as asking for a private key or claiming to belong to a project it does not belong to.
- The requester's relation to the project is plausible.
- The name, the description and the table are right.

This is not a code review. If you notice a security problem anyway, tell the owner in private, not in the request.

To approve a request, approve and merge its pull request; that closes the request. To decline it, say why on the request and close it. Closing the pull request without merging it also closes the request, but then the requester has to look for the reason.

## Updating or removing a listing

A listing is one file in `tools/`. To change it, open a pull request that edits that file; to remove it, one that deletes it. The same checks run on the pull request and show what still needs to change.

Commits have to be [signed](https://docs.github.com/en/authentication/managing-commit-signature-verification), or the pull request cannot be merged. Editing the file on github.com takes care of that. Please use a title like `chore: update <name>` or `chore: remove <name>`.

To add a listing, use the [form](../../issues/new/choose) instead of a pull request.

If you do not maintain the tool and something in its listing is outdated or wrong, [tell the maintainers](../../issues/new?template=outdated.yml).

## Layout

| Path | Purpose |
|---|---|
| [`CRITERIA.md`](CRITERIA.md) | What qualifies a tool, when it is removed, how the criteria change |
| `tools/` | One file per listed tool |
| `templates/` | The pages the tables are rendered into |
| `scripts/check.py` | The criteria checks |
| `scripts/generate.py` | Renders the listing tables |
| `.github/` | Request forms and workflows |

## Labels

The workflows rely on the labels `listing-request`, `meets-criteria`, `needs-changes` and `listing-check-failed`. The form for outdated listings adds `listing-outdated`, which no workflow acts on.

## Running the checks locally

```bash
python3 scripts/check.py                 # structure only
python3 scripts/check.py --live          # also links, repositories and /supported
python3 scripts/generate.py --out dist   # render the listing tables
```

No dependencies beyond Python 3.
