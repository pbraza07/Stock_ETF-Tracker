# TOS-compatible scanner release assessment — 2026-12-28

The owner explicitly accepts the historical ISRG replay differences on 30M
(+2.62 points) and 1H (+4.57 points). Other frames remain within one point.
This is scoped numerical acceptance of this replay, not a blanket data-quality
waiver or authorization to route from the research endpoint.

Authenticated replay: 2026-12-28 15:08 Eastern (1798488480 UTC epoch).
Gaps: 5M +0.49, 15M -0.12, 30M +2.62, 1H +4.57, 4H +0.97,
1D 0.00, 1W 0.00, 1Mo -0.02. Native chart history and timestamps are not
independently verified for every frame. Extended API omits some overnight bars.

Operational blockers:
- Main scanner is still the original feed. The staged scanner adapter uses
  regular-session Schwab histories, not the extended-clock scoring used in the
  accepted replay. Do not confuse the two models.
- The machine-authenticated candidate scanner feed is not deployed and must be
  independently validated without publishing or routing.
- Current main stock universe is 162 symbols. Read-only archive query found
  136 with 5m/daily history. Max 5m history is 3,798 rows; none had 7,800.
  116 had at least 4,200 daily rows. These counts alone do not establish
  contiguous coverage, especially for 4H and 1Mo.
- Verify per-symbol actual closed-bar coverage, stale handling, API rate budget
  and end-to-end cadence; do not silently drop symbols or use research-only
  incomplete/overnight data to route.
- Run isolated strategy and existing-position regression and duplicate-order
  checks; no live test orders. No changes to live strategy definitions.
- No production provider flag has been enabled, no deploy was triggered
  by this acceptance record, and no routing configuration has been modified.

The offline gate assesses acceptance and release-review eligibility separately.
An accepted result is never a live trading authorization.
