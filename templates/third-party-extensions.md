---
title: "Third-Party Extensions"
description: "Community packages that read or write x402 protocol extensions or provide adjacent utilities for x402 clients and servers."
---

This page is generated from the [x402 developer tools](https://github.com/mialbu/x402-dev-tools) repository. To request a listing or report an outdated one, open an issue there. ★ marks featured tools.

Extensions are a canonical x402 concept introduced in [x402 v2](https://github.com/x402-foundation/x402/blob/main/specs/x402-specification-v2.md). Resource servers advertise supported extensions on `PaymentRequired`, clients echo them on `PaymentPayload`, and normative extension definitions live under [specs/extensions](https://github.com/x402-foundation/x402/tree/main/specs/extensions).

The tables below split community packages by whether they touch the `extensions` field on x402 wire payloads.

## Interoperable x402 extensions

Packages that **read or write** the `extensions` property on x402 payloads (`PaymentRequired`, `PaymentPayload`, or settlement responses). That includes official extension keys such as `offer-receipt`, `builder-code`, or `reputation`, and third-party extension namespaces. A package does not need to depend on `@x402/core` as long as it can be registered into the canonical TypeScript, Go, or Python SDKs and remains wire-compatible.

{{table:interoperable-extensions}}

## Third-party utilities

Tools that **never touch** `extensions` on x402 payloads—pre-payment guards, fetch wrappers, monitoring middleware, or verification of detached signed artifacts without reading the payload `extensions` bag.

{{table:utilities}}
