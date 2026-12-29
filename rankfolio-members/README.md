# RankFolio member portal — isolated staging candidate

This branch adds an isolated, server-rendered member portal. It does not change
the existing static site, quote service, scanner, Schwab grant, routing, strategy
or notification worker. **Do not advertise it as a security boundary for the
legacy public site.** The existing static site and repository remain accessible
without this login until a separately validated cutover.

## Included
- Single administrator username reserved as `pbraza`; no built-in password.
- Six-character minimum, longer unique passwords strongly recommended.
- Scrypt password digests with per-password random salt; opaque, hashed, expiring
  session tokens; Secure, HttpOnly, host-only, Strict cookies; CSRF and exact
  origin validation, persistent login-attempt throttles.
- Admin-only server-side account creation (reader role only), disable/enable and
  reset; existing sessions revoked on disable/reset. No self-registration.
- Admin-only successful-login log: username, UTC timestamp, verified client IP
  (see proxy configuration below), approximate region or Unknown. 90-day
  retention window; old log entries pruned on login. Latest 300 displayed.
- Reader home: minimal high-level ranking explanations without percentages,
  model weights, provider labels or raw source metadata. Ranking and open
  modeled scorecard display via explicit field projections. No brokerage,
  connection, consent, trading, notification or refresh controls/routes.
- Existing administrator workspace link is a temporary staging convenience,
  *not* a replacement for the existing brokerage identity checks.
- Scorecard is modeled published performance, not proof of actual broker fills.
  No raw brokerage data or account identifiers exposed.

## Run in isolated staging only
Install dependencies with `python -m pip install -r requirements.txt`.
Set `RF_MEMBER_DB_PATH` to an absolute file on a private persistent disk, not
an ephemeral container filesystem. Set `RF_MEMBER_ORIGIN` to the exact HTTPS
origin (no trailing slash). Set `RF_ADMIN_BOOTSTRAP_PASSWORD` securely through
Render secret settings, never in code/chat; first boot creates pbraza and
subsequent boots cannot overwrite it. Remove bootstrap secret after verifying
login at a controlled point (a configuration restart may occur). Protect disk
and backups; restrict server access. Use one synchronous worker to bound
memory used by the deliberately expensive password hash.

    gunicorn --workers 1 --threads 1 --timeout 60 --bind 0.0.0.0:${PORT:-10000} 'member_portal:create_app()'

Only configure `RF_TRUSTED_PROXY_CIDRS` after verifying actual trusted ingress
proxy CIDRs and forwarded-header behavior; otherwise the log records the direct
peer rather than trusting spoofable headers. Configure `RF_GEOIP_DB` with a
properly licensed, updated offline city-level GeoIP database on the private
disk. Region is approximate; never infer it if missing. No IP data is sent to a
third-party geolocation service by this portal. Confirm IP privacy notice and
log retention before inviting users.

Tests: `python -m unittest -v test_member_portal`.
The suite uses temporary SQLite, no real grant, brokerage or live order calls.

## Required before production cutover
1. Inventory the real static application, service worker, data feeds and backend
   endpoints; decide which additional read-only pages are eligible (ETFs,
   charts, performance, etc.) and project their fields. Do not reuse the full
   public JS bundle as the reader client. Verify publisher field/license rules.
2. Move published data that must be private out of the public GitHub repository,
   release branch and public raw/CDN URLs. Prior public copies cannot be made
   confidential retroactively. Keep automated scanner publication and deployment
   workflows functional; assess repository visibility changes separately.
3. Choose persistent account storage (isolated disk or separate database
   schema). No provisioned resources or production data changes in this branch.
4. Integrate the administrator application behind server-side identity and RBAC.
   Same-origin authenticated admin UI/API proxy must preserve the existing Schwab
   device/account checks and OAuth callback identity; do not replace them.
   Require admin on privileged interactive endpoints, including brokerage connect,
   settings, refresh, push registration, data authorization and live account
   views. Keep machine-authenticated scanner/worker routes distinct, preserving
   their existing identity. A UI hide rule alone is not a security boundary.
5. Adopt a private, minimal server-side projection for actual order performance
   if desired, explicitly excluding account identifiers, broker order IDs,
   balances, positions unrelated to the scorecard and credentials; verify
   modeled vs actual and do not grant brokerage write permissions.
6. Stage and test role bypass/direct routes, malicious POST, origin, CSRF,
   session expiration, password throttling, login logs, OAuth callbacks,
   publication, quote refresh, push delivery and all five strategies with fake
   orders only. Confirm admin can use all existing pages and reader only
   authorized pages. No real-money test trades.
7. Coordinate after-hours cutover and retire/redirect public legacy paths only
   after tests, secure bootstrap and rollback verified. The currently scheduled
   4H production rollout must remain unchanged. Do not deploy this candidate
   to the order/notification service.

No admin password, user database, session, IP records or secrets are included.
