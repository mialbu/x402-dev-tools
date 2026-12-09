# Listing criteria

These criteria decide whether a third-party tool or facilitator is listed in the x402 developer tools. They are checked by a workflow when a listing is requested and again every month.

A listing is not an endorsement or a security review of the tool.

## Two tiers

- **Listed**: the tool meets every criterion below. This is decided by the checks, not by a person.
- **Featured**: a listed tool that a member of the allowlist has marked as high-value. See [Featured tools](#featured-tools).

## All listings

- The same package or service has one row across all tables. Separate products of one vendor, such as an SDK and a facilitator, are separate tools.
- Every link in the row resolves.
- The description says what the tool does in one sentence, without prices or marketing claims.

## SDKs, extensions and utilities

- The tool is something an x402 developer uses to build a client, server or facilitator. A hosted service that is only paid for over x402 is not a developer tool; publish it through a discovery layer such as the [Bazaar](https://docs.x402.org/extensions/bazaar) instead.
- The tool is open source under an [OSI-approved license](https://opensource.org/licenses), and the row links its repository. The repository contains the source of the tool itself, not only a client for a closed-source service.
- The repository is not archived or marked as deprecated.
- The request cites the file where the tool integrates with x402. For an interoperable extension, that is where it reads or writes `extensions`.

## Facilitators

A facilitator may be closed source, paid, or require an API key.

- It exposes `/supported`, `/verify` and `/settle`, so it works with the official SDKs. `/supported` is publicly reachable without credentials and returns a valid protocol v2 response that includes at least one mainnet network. `/verify` and `/settle` are described in public API documentation.
- It settles real payment volume, or the network it serves names it as a facilitator. For the latter, the request links the network's official documentation that names it, or evidence that the network's foundation operates it.

## Removal

A row is removed when its tool no longer meets these criteria. A notice is first posted on an issue in this repository, naming the criterion and mentioning the requester. If the tool does not meet the criteria again within 30 days, the row is removed. A listing that puts users at risk is removed immediately. A removed tool can be requested again.

## Featured tools

- Only members of the allowlist team mark a tool as featured, by adding it to [`featured.json`](featured.json) with a one-line reason.
- Nobody features a tool they are affiliated with.
- A featured entry expires 12 months after it was added unless it is renewed.

## Changing the criteria

A change to this file is a pull request approved by the x402 core maintainers. A stricter criterion applies to existing listings 30 days after it is merged; after that, the removal process above applies.
