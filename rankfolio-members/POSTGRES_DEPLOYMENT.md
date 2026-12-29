# RankFolio member PostgreSQL migration — staged, not run on production

Reuse the existing paid Render instance in the same workspace and region:
amanda-realtor-db (Virginia), using the existing logical database, with a
separate `rankfolio_members` schema and a dedicated runtime login role.
No new paid database, no change to existing trade data or DB-wide settings.
The managed Render connector is read-only; DDL cannot be applied with it.

## Secure provisioning
1. First complete the isolated PostgreSQL CI fixture. Separately verify backup
   availability and inspect existing role/schema grants. Run the staged
   `001_member_schema.sql` as the database administrator using an authorized
   secure psql session against the existing database. It installs the isolated
   schema, a NOLOGIN grant role, and a restricted tracked-order view. It does
   not alter existing RankFolio tables or any strategy, token or order.
2. In an authorized psql session create a dedicated login (do not grant the
   original database owner role or use shared admin credentials in the app):
   
       CREATE ROLE rankfolio_members_login LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS IN ROLE rankfolio_members_access;
       \password rankfolio_members_login
   
   Use a unique randomly generated database password with the secure psql
   prompt, not a chat message or repository. Verify the new role has no access
   to trading tables, broker credentials, other apps, share configuration, or
   other private schema objects, including inherited/public grants. Confirm
   database connect rights, no owner memberships and no ability to SET ROLE to
   a privileged role. Stop if any unexpected effective grants exist. Use
   the internal connection URL with this restricted login, not the existing
   administrator credentials.
3. Authorize the sanitized actual-order share with
   `002_enable_live_sharing.sql` only after confirming the intended solely
   connected Schwab owner, data sharing consent and view isolation. It pins a
   single account server-side, not accessible to members, and makes no API
   requests. It may be disabled later via the isolated share_config flag.
4. Provision a separate Render web service, same region Virginia, branch
   rankfolio-members-postgres-stage, root directory rankfolio-members,
   auto-deploy off. Do not deploy to rankfolio-quotes or change the public
   static service yet. Build: `pip install -r requirements.txt`. Start:
   
       gunicorn --workers 1 --threads 1 --timeout 60 --bind 0.0.0.0:$PORT 'postgres_store:create_app()'
   
   Health: /health. Use secure Render Dashboard environment variables:
   RF_MEMBER_DATABASE_URL (restricted member-role internal URL),
   RF_MEMBER_ORIGIN (exact HTTPS origin without trailing slash), and
   RF_ADMIN_BOOTSTRAP_PASSWORD (unique initial pbraza password, minimum 6;
   a longer unique password is recommended). First boot creates only pbraza
   if absent, and any future restart cannot replace that account. Verify
   sign-in and remove bootstrap secret from the environment at a controlled
   time. Do not share password or credentials in chat. Set trusted proxy
   CIDRs and GeoIP database as described in README after verification.
5. Verify the service with admin and regular roles without any brokerage
   connections, trade tests or scanner invocations. Actual tracked order
   performance only uses previously stored broker snapshots and existing
   cached marks. Costs/marks absent or stale produce no fabricated return;
   filled/replaced ambiguous orders omitted. It does not assert actual
   portfolio positions, exact execution timestamps or full brokerage
   reconciliation. No account IDs, order IDs, quantities, balances, broker
   credentials or raw JSON are exposed to reader routes.

## Remaining production migration
The legacy site and repository feeds remain public. The new portal cannot be
the sole access boundary until the full legacy admin UI and API access have
been migrated, worker-only and OAuth paths regression-tested, public raw
publication moved to private authenticated storage, and the existing static
URL retired or safely redirected. Do not change repository visibility, deploy
to rankfolio-quotes or retire the static site without a validated replacement,
publication path and rollback. User login must complement—not replace—the
existing Schwab device/account authorization. The 4H rollout already
scheduled is independent and must not have its commit or deployment changed.

The existing member portal displays rankings, current modeled orders, settings
and actual tracked-order projection. Additional legacy market features and
full admin workspace must be ported/secured before declaring full migration.

## Layout release and locked service
The selected role-aware layouts are implemented in layouts.py: 01 Institutional
Pro and 06 Market Heatmap for administrators, 07 Member Experience for readers,
04 Strategy Intelligence for scorecards. The admin-only Original selector
restores the baseline portal appearance for every portal page; the legacy
workspace link remains until full legacy access migration. Layout preferences
are a secure presentation-only cookie and are never authorization evidence.
The heatmap uses the mean daily percentage change of tracked stocks per sector;
the scorecard summary uses mean returns of available open rows, not portfolio
returns. No new provider requests or trading actions are introduced.

For the separate setup-locked Render service use startup:
`gunicorn --workers 1 --threads 1 --timeout 60 --bind 0.0.0.0:$PORT 'setup_wsgi:create_app()'`.
Without RF_MEMBER_DATABASE_URL, every user/data route is denied with 503 and
/health explicitly reports "setup-locked"; /ready returns 503. Once a properly
restricted URL is set, the configured app starts only if the expected schema,
view and administrator are available; /ready verifies actual database readiness.

Optionally use the operator-only secure script `provision_members.py` from a
trusted SQL-capable terminal. It prompts for credentials via getpass (no echo),
checks the exact database, asks for backup confirmation, installs the isolated
schema, creates a dedicated limited login using a SCRAM verifier, checks
unexpected effective grants, and seeds pbraza only if absent. It never
uses the production QR/order service. If the role already exists it stops;
never rerun blindly after partial failure. Additional permission and connection
checks must still be completed before user migration. Render service must
receive only the dedicated role connection URL through its secret settings.
