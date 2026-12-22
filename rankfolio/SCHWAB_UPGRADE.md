# RankFolio Schwab upgrade
Phase 1 is deliberately read-only: four grouped navigation destinations, expanded authenticated quote fields and ETF coverage, a V3 research preview (no signal publishing), and a separate backend portfolio/orders change. The V1/V2 scanner, routing worker, order permissions, and exit rules remain unchanged.

## Release gates
1. Run the fixture and JavaScript unit tests. Test the mobile and desktop navigation in a real browser, including language switching, direct links, back navigation, and account view.
2. Test the backend on a connected test account, without placing orders: check equity/ETF/futures entitlement and timestamp accuracy, missing fields, delayed data, 401/409 handling, and the quote refresh load on the existing free service.
3. Verify private market and portfolio data are not present in public static assets or logs. Deploy the backend before the frontend; check V1/V2 router health and order reconciliation without submitting test orders.
4. Remaining work: single server-owned Schwab streaming connection (entitlement, reconnect, subscriptions, rate limits, heartbeat, cache freshness); closed-bar indicator provider migration with gap/fallback tracking; read-only on-demand option-chain analytics; fundamental grade calibration; futures/sector/FX market context; portfolio exposure and transaction reconciliation; execution telemetry from publication through broker fills; a persistent V3 simulation ledger and historical walk-forward evaluation alongside V1/V2. Never route V3 live without explicit later approval and validated forward results.
5. No hosting plan changes are authorized by this release. Confirm any always-on hosting cost separately if continuous streaming requires it.
