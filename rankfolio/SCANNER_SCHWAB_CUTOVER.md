# Schwab scanner migration candidate — not enabled in production

This is a staged migration of new-entry scanner inputs only. Existing-position
observations, order routing, strategies, notifications, and refresh scheduling
are not modified. The previous default (Yahoo) remains until a validated
cutover. The verified eight-frame calculator is shared with the grade preview.
V1 uses its existing scoring model and V2 uses the current directional model.
The first provider scan establishes a baseline without emitting entry/grade
transitions; subsequent scans use current provider grades only.

Backend companion: a separate read-only history endpoint at
/api/scanner/schwab-inputs, authenticated using the existing exact main monitor
workflow identity. It resolves one authorized grant only and refuses ambiguous
or expired grants. It does not refresh tokens, place orders, or write data.
It paces requests and backs off on provider HTTP 429.

Validation gates before enabling RANKFOLIO_SCANNER_PROVIDER=schwab:
- Verify the backend route in a safe deploy window, with no pending
  unsubmitted routing reservations.
- Validate the authenticated endpoint from the exact approved main scanner
  workflow; use validate_scanner_feed.py only, no publish or checkpoint steps.
- Measure coverage, missing/short histories, latency and API throttling on the
  whole scanner universe plus sector benchmarks, and confirm 15-minute timing.
- The archive currently has insufficient 4H history; the candidate requests
  240 days of 5m data, with 30m fallback, and 20-year daily data as needed.
  A full fresh sweep may exceed the scheduling budget, especially with cold
  daily history; do not activate until incremental long-history caching,
  rate-budget measurements and the full-universe shadow run are complete.
- Confirm no scanner notification or live order was sent during validation.
- Preserve source-transition baseline and existing-position marking.
- Source changes can change future signals; do not promise identical entries.

Production environment and workflow deliberately unchanged.
