# Setting this up in the x402 organisation

What an organisation admin needs to create before this repository can go live.

## 1. Repository

- Create `x402-foundation/dev-tools` (public) and push this repository's contents to it.
- Replace `mialbu/x402-dev-tools` with the new repository name in `templates/`, `.github/ISSUE_TEMPLATE/` and `README.md`.
- Settings → Actions → General → enable "Allow GitHub Actions to create and approve pull requests".
- Settings → Moderation → Code review limits → limit approvals to users with explicit access.
- Protect `main`: require a pull request and one approving review, and require review from code owners.
- Create the labels `listing-request`, `meets-criteria`, `needs-changes` and `listing-check-failed`.

## 2. Teams and code owners

| Team | Access | Owns |
|---|---|---|
| `dev-tools` | Write on this repository only | `tools/`: merges requests that pass the checks, handles objections |
| `core` (existing) | Write on this repository | The rules and what enforces them: `CRITERIA.md`, `README.md`, `.github/` (workflows, request forms, this ownership file), `scripts/`, `templates/`, `docs/` |

Replace the placeholder owner in `.github/CODEOWNERS` with these two teams. A team can only be a code owner if it is visible and has write access to the repository.

With "require review from code owners" switched on in step 1, a change to the criteria, the workflows, the request forms or the scripts needs an approval from a core maintainer, while a new listing needs one from the `dev-tools` team.

## 3. GitHub App for the docs sync

The sync opens a pull request in `x402-foundation/x402`, which the built-in workflow token cannot do.

- Register a GitHub App in the organisation with repository permissions **Contents: read and write** and **Pull requests: read and write**.
- Install it on `x402-foundation/dev-tools` and `x402-foundation/x402` only.
- Store its ID and private key as the secrets `SYNC_APP_ID` and `SYNC_APP_PRIVATE_KEY` in this repository.
- Set the repository variable `DOCS_REPO` to `x402-foundation/x402`.

The app can open a pull request in the protocol repository but cannot merge it: the existing review requirement on `main` still applies.

## 4. Switch on notices

Set the repository variable `NOTIFY` to `true`. Until then the monthly check only reports what it would do and notifies nobody.

## 5. In the protocol repository

One pull request that:

- replaces the three listing pages in `docs/dev-tools/` with the generated versions,
- points `docs/dev-tools/overview.md`, `CONTRIBUTING.md` and the contributing skill to this repository,
- tells the docs bot in `docs/AGENTS.md` that those pages are generated and must not be edited,
- makes the labeler comment on pull requests that edit those pages directly.

The open listing pull requests are then closed with a pointer to the request forms here.
