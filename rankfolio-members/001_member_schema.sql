-- Run once by the existing database administrator, in the same database.
-- No changes, grants or writes to existing RankFolio trading tables.
BEGIN;
SET LOCAL lock_timeout='2s';
SET LOCAL statement_timeout='15s';
CREATE SCHEMA IF NOT EXISTS rankfolio_members;
REVOKE ALL ON SCHEMA rankfolio_members FROM PUBLIC;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='rankfolio_members_access') THEN
    CREATE ROLE rankfolio_members_access NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='rankfolio_members_access' AND
      (rolcanlogin OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)) THEN
    RAISE EXCEPTION 'Unexpected membership role properties';
  END IF;
END $$;
CREATE TABLE IF NOT EXISTS rankfolio_members.users (
  username text PRIMARY KEY CHECK (username ~ '^[a-z0-9][a-z0-9_.-]{2,31}$'),
  password_hash text NOT NULL, role text NOT NULL CHECK(role IN ('admin','reader')),
  active integer NOT NULL CHECK(active IN (0,1)), created bigint NOT NULL,
  CHECK((username='pbraza')=(role='admin'))
);
CREATE TABLE IF NOT EXISTS rankfolio_members.sessions (
  token_hash text PRIMARY KEY, username text NOT NULL REFERENCES rankfolio_members.users(username),
  csrf text NOT NULL, expires bigint NOT NULL
);
CREATE TABLE IF NOT EXISTS rankfolio_members.login_attempts (
  username text NOT NULL, ip text NOT NULL, at bigint NOT NULL
);
CREATE INDEX IF NOT EXISTS member_attempts_user ON rankfolio_members.login_attempts(username,at);
CREATE INDEX IF NOT EXISTS member_attempts_ip ON rankfolio_members.login_attempts(ip,at);
CREATE TABLE IF NOT EXISTS rankfolio_members.login_log (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, username text NOT NULL, at bigint NOT NULL,
  ip text NOT NULL, region text NOT NULL
);
CREATE INDEX IF NOT EXISTS member_log_at ON rankfolio_members.login_log(at);
-- Explicit opt-in and single-owner binding set by the database administrator.
-- No permission to update this table is granted to the member runtime.
CREATE TABLE IF NOT EXISTS rankfolio_members.share_config (
  slot integer PRIMARY KEY CHECK(slot=1), owner_id text NOT NULL, enabled boolean NOT NULL DEFAULT false
);
CREATE OR REPLACE VIEW rankfolio_members.member_open_orders WITH (security_barrier=true) AS
WITH bound AS (
    SELECT c.owner_id FROM rankfolio_members.share_config c
    JOIN rankfolio.broker_connection b ON b.owner_id=c.owner_id
    WHERE c.slot=1 AND c.enabled AND (SELECT count(*) FROM rankfolio.broker_connection)=1
), parsed AS (
    SELECT i.owner_id,i.signal_id,i.symbol,i.side,i.broker_order_id,
      i.broker_snapshot->>'status' AS status,
      CASE WHEN i.broker_snapshot->>'filled' ~ '^[0-9]{1,12}(\.[0-9]{1,12})?$'
           THEN (i.broker_snapshot->>'filled')::numeric END AS filled,
      CASE WHEN i.broker_snapshot->>'filledCost' ~ '^[0-9]{1,18}(\.[0-9]{1,12})?$'
           THEN (i.broker_snapshot->>'filledCost')::numeric END AS cost,
      i.exit_signal->>'strategyVersion' AS version
    FROM rankfolio.routing_intent i JOIN bound USING(owner_id)
), buy AS (
    SELECT owner_id,signal_id,symbol,max(filled) AS qty,max(cost) AS cost,max(version) AS version
    FROM parsed WHERE side='BUY' GROUP BY owner_id,signal_id,symbol
    HAVING count(*)=1 AND count(*) FILTER (WHERE status='FILLED' AND filled>0 AND broker_order_id IS NOT NULL)=1
), sell AS (
    SELECT owner_id,signal_id,symbol,
      sum(CASE WHEN status IN ('FILLED','WORKING','PARTIALLY_FILLED','CANCELED','EXPIRED','REJECTED') THEN coalesce(filled,0) ELSE 0 END) AS sold,
      bool_or(filled IS NULL OR broker_order_id IS NULL OR status IS NULL
        OR status NOT IN ('FILLED','WORKING','PARTIALLY_FILLED','CANCELED','EXPIRED','REJECTED','REPLACED')
        OR (status='REPLACED' AND filled<>0)) OR count(*)<>count(DISTINCT broker_order_id) AS ambiguous
    FROM parsed WHERE side='SELL' GROUP BY owner_id,signal_id,symbol
), tracked AS (
    SELECT b.owner_id,b.symbol,b.version,
      CASE WHEN b.cost>0 THEN b.cost/b.qty END AS entry_price
    FROM buy b LEFT JOIN sell s USING(owner_id,signal_id,symbol)
    WHERE NOT coalesce(s.ambiguous,false) AND b.qty>coalesce(s.sold,0)
), marks AS (
    SELECT t.*,
      CASE WHEN q.quote->>'price' ~ '^[0-9]{1,12}(\.[0-9]{1,12})?$' THEN (q.quote->>'price')::numeric END AS last_mark,
      q.source_ms AS mark_ms,
      CASE WHEN q.quote->>'realtime'='true'
        AND q.source_ms BETWEEN (extract(epoch FROM now())-180)*1000 AND (extract(epoch FROM now())+5)*1000
        AND q.observed_at BETWEEN now()-interval '180 seconds' AND now()+interval '5 seconds'
        THEN true ELSE false END AS fresh
    FROM tracked t LEFT JOIN rankfolio.schwab_quote_cache q ON q.owner_id=t.owner_id AND q.symbol=t.symbol
)
SELECT symbol,
       CASE WHEN version IN ('V1','V2','V3','V4','V4.1') THEN version
            WHEN version='V41' THEN 'V4.1' ELSE 'Unclassified' END AS strategy,
       round(entry_price,4) AS entry_price,
       CASE WHEN last_mark>0 THEN round(last_mark,4) END AS mark_price,
       CASE WHEN fresh AND last_mark>0 AND entry_price>0 THEN round((last_mark/entry_price-1)*100,2) END AS pnl_pct,
       CASE WHEN last_mark>0 THEN mark_ms END AS mark_ms,
       CASE WHEN last_mark IS NULL OR last_mark<=0 THEN 'Unavailable'
            WHEN fresh THEN 'Current cached mark' ELSE 'Last recorded / stale' END AS mark_status
FROM marks;
REVOKE ALL ON ALL TABLES IN SCHEMA rankfolio_members FROM PUBLIC;
GRANT USAGE ON SCHEMA rankfolio_members TO rankfolio_members_access;
GRANT SELECT,INSERT,UPDATE ON rankfolio_members.users TO rankfolio_members_access;
GRANT SELECT,INSERT,DELETE ON rankfolio_members.sessions,rankfolio_members.login_attempts,rankfolio_members.login_log TO rankfolio_members_access;
GRANT USAGE ON SEQUENCE rankfolio_members.login_log_id_seq TO rankfolio_members_access;
GRANT SELECT ON rankfolio_members.member_open_orders TO rankfolio_members_access;
COMMIT;
-- After reviewing privacy/authorization and confirming exactly one connected
-- account, run the separately reviewed opt-in transaction. Do not print owner IDs.
