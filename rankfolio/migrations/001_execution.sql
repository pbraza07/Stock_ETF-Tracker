BEGIN;
CREATE SCHEMA IF NOT EXISTS rankfolio;
CREATE TABLE IF NOT EXISTS rankfolio.broker_connection (
    owner_id text PRIMARY KEY,
    encrypted_credentials bytea NOT NULL,
    encrypted_account_hash bytea,
    last_account_read timestamptz,
    reconnect_required boolean NOT NULL DEFAULT false
);
CREATE TABLE IF NOT EXISTS rankfolio.trading_settings (
    owner_id text PRIMARY KEY REFERENCES rankfolio.broker_connection,
    sizing_mode text NOT NULL CHECK (sizing_mode IN ('shares','dollars')),
    shares integer CHECK (shares > 0),
    dollars numeric CHECK (dollars > 0),
    symbols text[] NOT NULL DEFAULT '{}',
    sectors text[] NOT NULL DEFAULT '{}',
    enabled_at timestamptz,
    CHECK ((sizing_mode = 'shares' AND shares IS NOT NULL) OR
           (sizing_mode = 'dollars' AND dollars IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS rankfolio.trade (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection,
    signal_id text NOT NULL,
    symbol text NOT NULL CHECK (symbol <> '' AND symbol = upper(trim(symbol))),
    published_at timestamptz NOT NULL,
    reserved_at timestamptz NOT NULL DEFAULT now(),
    requested_shares integer NOT NULL CHECK (requested_shares > 0),
    exit_rule jsonb NOT NULL,
    completed_at timestamptz,
    UNIQUE (owner_id, signal_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS trade_active_symbol
ON rankfolio.trade (owner_id, symbol) WHERE completed_at IS NULL;
CREATE TABLE IF NOT EXISTS rankfolio.broker_order (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trade_id bigint NOT NULL REFERENCES rankfolio.trade,
    side text NOT NULL CHECK (side IN ('BUY','SELL')),
    quantity integer NOT NULL CHECK (quantity > 0),
    limit_price numeric CHECK (limit_price > 0),
    broker_order_id text,
    status text NOT NULL,
    filled_quantity numeric NOT NULL DEFAULT 0 CHECK (filled_quantity BETWEEN 0 AND quantity),
    average_fill_price numeric CHECK (average_fill_price > 0),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS rankfolio.remembered_device (
    token_hash text PRIMARY KEY,
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection(owner_id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS versions text[] NOT NULL DEFAULT ARRAY['V2'];
CREATE TABLE IF NOT EXISTS rankfolio.routing_intent (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection(owner_id),
    signal_id text NOT NULL,
    symbol text NOT NULL,
    side text NOT NULL CHECK (side IN ('BUY', 'SELL')),
    quantity integer NOT NULL CHECK (quantity > 0),
    limit_price numeric NOT NULL CHECK (limit_price > 0),
    reserved_at timestamptz NOT NULL DEFAULT now(),
    broker_order_id text,
    broker_snapshot jsonb,
    terminal_at timestamptz,
    UNIQUE (owner_id, signal_id, side),
    UNIQUE (owner_id, broker_order_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS routing_intent_active_side
ON rankfolio.routing_intent (owner_id, symbol, side) WHERE terminal_at IS NULL;
CREATE TABLE IF NOT EXISTS rankfolio.routing_signal (
    cohort text NOT NULL CHECK (cohort IN ('v1-live', 'live')),
    signal_id text NOT NULL,
    published_at timestamptz NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (cohort, signal_id)
);
CREATE INDEX IF NOT EXISTS routing_signal_published_at ON rankfolio.routing_signal (published_at);
CREATE TABLE IF NOT EXISTS rankfolio.routing_restart_simulation (
    run_id text PRIMARY KEY,
    submissions integer NOT NULL DEFAULT 0,
    accepted_order_id bigint,
    recovered_order_id bigint,
    submit_pid integer,
    recovery_pid integer,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE rankfolio.routing_intent ADD COLUMN IF NOT EXISTS exit_signal jsonb;
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS v3_sim_enabled_at timestamptz;
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS v3_live_enabled_at timestamptz;
ALTER TABLE rankfolio.routing_signal DROP CONSTRAINT IF EXISTS routing_signal_cohort_check;
ALTER TABLE rankfolio.routing_signal ADD CONSTRAINT routing_signal_cohort_check CHECK (cohort IN ('v1-live','live','v3-live','v4-live'));
CREATE TABLE IF NOT EXISTS rankfolio.v3_forward_state (
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection,
    symbol text NOT NULL, mode text NOT NULL CHECK (mode IN ('paper','live')),
    enabled_at timestamptz NOT NULL, bar_at bigint NOT NULL, above boolean NOT NULL,
    PRIMARY KEY(owner_id,symbol,mode)
);
CREATE TABLE IF NOT EXISTS rankfolio.v3_paper_signal (
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection,
    signal_id text NOT NULL, symbol text NOT NULL, payload jsonb NOT NULL,
    outcome jsonb, closed_at timestamptz,
    PRIMARY KEY(owner_id,signal_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS v3_paper_active_symbol ON rankfolio.v3_paper_signal(owner_id,symbol) WHERE closed_at IS NULL;
CREATE TABLE IF NOT EXISTS rankfolio.v3_worker_status (
    owner_id text PRIMARY KEY REFERENCES rankfolio.broker_connection,
    scanned_at timestamptz NOT NULL, checked integer NOT NULL
);
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS v4_live_enabled_at timestamptz;
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS v4_sim_enabled_at timestamptz;
CREATE TABLE IF NOT EXISTS rankfolio.v4_paper_signal (
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection,
    signal_id text NOT NULL, symbol text NOT NULL, payload jsonb NOT NULL,
    outcome jsonb, closed_at timestamptz,
    PRIMARY KEY(owner_id,signal_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS v4_paper_active_symbol ON rankfolio.v4_paper_signal(owner_id,symbol) WHERE closed_at IS NULL;
CREATE TABLE IF NOT EXISTS rankfolio.v4_worker_status (
    owner_id text PRIMARY KEY REFERENCES rankfolio.broker_connection,
    scanned_at timestamptz NOT NULL, checked integer NOT NULL
);

CREATE TABLE IF NOT EXISTS rankfolio.independent_paper (
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection,
    symbol text NOT NULL, bar bigint NOT NULL, payload jsonb NOT NULL,
    outcome jsonb, closed boolean NOT NULL DEFAULT false,
    PRIMARY KEY(owner_id,symbol,bar)
);
CREATE UNIQUE INDEX IF NOT EXISTS independent_open ON rankfolio.independent_paper(owner_id,symbol) WHERE NOT closed;
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS v41_sim boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS rankfolio.adaptive_book (
    owner_id text PRIMARY KEY REFERENCES rankfolio.broker_connection ON DELETE CASCADE,
    revision bigint NOT NULL, state jsonb NOT NULL
);
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS v41_live_enabled_at timestamptz;
CREATE UNIQUE INDEX IF NOT EXISTS v41_slot ON rankfolio.routing_intent(owner_id,(exit_signal->>'expires'))
    WHERE exit_signal->>'rule'='adaptive-bracket-1';
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS v1_sim_at timestamptz;
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS v2_sim_at timestamptz;
CREATE TABLE IF NOT EXISTS rankfolio.classic_paper (
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection ON DELETE CASCADE,
    version text NOT NULL CHECK(version IN ('V1','V2')),
    signal_id text NOT NULL, symbol text NOT NULL, payload jsonb NOT NULL,
    outcome jsonb, closed_at timestamptz,
    PRIMARY KEY(owner_id,version,signal_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS classic_paper_open ON rankfolio.classic_paper(owner_id,version,symbol) WHERE closed_at IS NULL;
CREATE TABLE IF NOT EXISTS rankfolio.sale_days (
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection ON DELETE CASCADE,
    ticker text NOT NULL, sold_on date NOT NULL, PRIMARY KEY(owner_id,ticker,sold_on)
);
CREATE OR REPLACE VIEW rankfolio.paper_sales_today AS
SELECT owner_id,translate(symbol,'-/','..') AS ticker FROM (
 SELECT owner_id,symbol,(outcome->>'exitAt')::bigint AS sold FROM rankfolio.classic_paper WHERE closed_at IS NOT NULL
 UNION ALL SELECT owner_id,symbol,(outcome->>'exitAt')::bigint FROM rankfolio.v3_paper_signal WHERE closed_at IS NOT NULL
 UNION ALL SELECT owner_id,symbol,(outcome->>'exitAt')::bigint FROM rankfolio.v4_paper_signal WHERE closed_at IS NOT NULL
 UNION ALL SELECT owner_id,symbol,(outcome->>'at')::bigint FROM rankfolio.independent_paper WHERE closed
 UNION ALL SELECT owner_id,j->>'symbol',(j->>'at')::bigint FROM rankfolio.adaptive_book
 CROSS JOIN LATERAL jsonb_array_elements(state->'recent') AS j
) p WHERE (to_timestamp(sold) AT TIME ZONE 'America/New_York')::date=(now() AT TIME ZONE 'America/New_York')::date;
COMMIT;




-- Read-only quotes, scoped to the same authorized owner as the broker grant.
CREATE TABLE IF NOT EXISTS rankfolio.schwab_quote_cache (
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection(owner_id) ON DELETE CASCADE,
    symbol text NOT NULL, quote jsonb NOT NULL, source_ms bigint NOT NULL,
    observed_at timestamptz NOT NULL, requested_at timestamptz,
    PRIMARY KEY(owner_id,symbol)
);

-- Detailed research-only company fundamentals, separate from order and quote state.
CREATE TABLE IF NOT EXISTS rankfolio.schwab_fundamental_cache (
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection(owner_id) ON DELETE CASCADE,
    symbol text NOT NULL, fields jsonb NOT NULL, field_times jsonb NOT NULL,
    checked_ms bigint NOT NULL, PRIMARY KEY(owner_id,symbol)
);

-- Owner-scoped, research-only score history. No order tables are changed.
CREATE TABLE IF NOT EXISTS rankfolio.fundamental_grade_book (
    owner_id text PRIMARY KEY REFERENCES rankfolio.broker_connection(owner_id) ON DELETE CASCADE,
    updated_ms bigint NOT NULL, payload jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS rankfolio.fundamental_grade_history (
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection(owner_id) ON DELETE CASCADE,
    symbol text NOT NULL, bucket bigint NOT NULL, observed_ms bigint NOT NULL,
    score integer NOT NULL, coverage integer NOT NULL, reference_price numeric, price_ms bigint,
    PRIMARY KEY(owner_id,symbol,bucket)
);
CREATE INDEX IF NOT EXISTS fundamental_grade_history_marks ON rankfolio.fundamental_grade_history(owner_id,symbol,price_ms);
CREATE TABLE IF NOT EXISTS rankfolio.fundamental_grade_alert_device (
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection(owner_id) ON DELETE CASCADE,
    device_id text PRIMARY KEY, enabled boolean NOT NULL, bound_ms bigint NOT NULL
);

-- V2-only entry controls: additive, owner-scoped, existing orders untouched.
BEGIN;
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS v2_dollars numeric NOT NULL DEFAULT 5000 CHECK (v2_dollars>0);
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS v2_max_exposure numeric NOT NULL DEFAULT 20000 CHECK (v2_max_exposure>0);
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS v2_max_positions integer NOT NULL DEFAULT 4 CHECK (v2_max_positions BETWEEN 1 AND 100);
-- Old unidentified buys are counted conservatively. An unresolved market buy
-- has no enforceable execution ceiling, so new V2 entries must await reconciliation.
CREATE OR REPLACE VIEW rankfolio.v2_risk_usage AS
SELECT owner_id, count(*) AS slots,
       coalesce(sum(committed),0) AS committed,
       count(*) FILTER (WHERE committed IS NULL) AS unverified,
       coalesce(sum(CASE WHEN status NOT IN ('FILLED','CANCELED','EXPIRED','REJECTED') OR status IS NULL THEN committed ELSE 0 END),0) AS pending
FROM (
  SELECT i.owner_id, i.broker_snapshot->>'status' AS status,
    CASE
      WHEN i.exit_signal->>'buyOrderType'='LIMIT' THEN
        greatest(i.quantity*i.limit_price, coalesce((i.broker_snapshot->>'filledCost')::numeric,0))
      WHEN i.broker_snapshot->>'status' IN ('FILLED','CANCELED','EXPIRED','REJECTED')
         AND i.broker_snapshot->>'filledCost' IS NOT NULL THEN
        (i.broker_snapshot->>'filledCost')::numeric
      ELSE NULL
    END AS committed
  FROM rankfolio.routing_intent i
  WHERE i.side='BUY' AND i.terminal_at IS NULL
    AND coalesce(i.exit_signal->>'entryRules','') NOT IN ('three-frame-v1','v3-composite-1','v4-precision-1','adaptive-bracket-1')
    AND i.signal_id NOT LIKE 'v41/%'
    AND NOT EXISTS (SELECT 1 FROM rankfolio.routing_signal r WHERE r.signal_id=i.signal_id AND r.cohort IN ('v1-live','v3-live','v4-live')
        AND coalesce(i.exit_signal->>'entryRules','') NOT IN ('six-frame-v1','six-frame-v2'))
) active
GROUP BY owner_id;
COMMIT;

-- Shared portfolio risk mode for all live strategies (V1, V2, V3, V4, V4.1).
-- Retain the saved V2 dollar/slot limits and preserve the legacy sizing fields.
BEGIN;
ALTER TABLE rankfolio.trading_settings ADD COLUMN IF NOT EXISTS portfolio_risk_enabled boolean NOT NULL DEFAULT true;
CREATE OR REPLACE VIEW rankfolio.portfolio_risk_usage AS
SELECT owner_id, count(*) AS slots, coalesce(sum(committed),0) AS committed,
       count(*) FILTER (WHERE committed IS NULL) AS unverified,
       coalesce(sum(CASE WHEN status IN ('FILLED','CANCELED','EXPIRED','REJECTED','Linked exits working','Waiting for linked exits to settle','Closing order pending','Verify linked exits') THEN 0 ELSE committed END),0) AS pending
FROM (
  SELECT i.owner_id, i.broker_snapshot->>'status' AS status,
    CASE
      WHEN i.exit_signal->>'buyOrderType'='LIMIT'
        OR (i.signal_id LIKE 'v41/%' AND i.exit_signal->'order'->>'orderType'='LIMIT') THEN
        -- Keep the full bounded buy reservation until the verified exit closes it.
        greatest(i.quantity*i.limit_price, coalesce((i.broker_snapshot->>'filledCost')::numeric,0))
      WHEN i.broker_snapshot->>'status' IN ('FILLED','CANCELED','EXPIRED','REJECTED')
         AND i.broker_snapshot->>'filledCost' IS NOT NULL THEN
        (i.broker_snapshot->>'filledCost')::numeric
      ELSE NULL
    END AS committed
  FROM rankfolio.routing_intent i
  WHERE i.side='BUY' AND i.terminal_at IS NULL
) active GROUP BY owner_id;
COMMIT;

-- Authorization lifecycle metadata, separate from encrypted grants and trading settings.
BEGIN;
ALTER TABLE rankfolio.broker_connection ADD COLUMN IF NOT EXISTS authorized_at timestamptz;
ALTER TABLE rankfolio.broker_connection ADD COLUMN IF NOT EXISTS access_expires_at timestamptz;
ALTER TABLE rankfolio.broker_connection ADD COLUMN IF NOT EXISTS last_token_refresh_at timestamptz;
ALTER TABLE rankfolio.broker_connection ADD COLUMN IF NOT EXISTS reconnect_at timestamptz;
ALTER TABLE rankfolio.broker_connection ADD COLUMN IF NOT EXISTS reauthorized_at timestamptz;
CREATE TABLE IF NOT EXISTS rankfolio.connection_alert_device (
    device_id text PRIMARY KEY,
    owner_id text NOT NULL REFERENCES rankfolio.broker_connection(owner_id) ON DELETE CASCADE,
    device_key text NOT NULL REFERENCES rankfolio.remembered_device(token_hash) ON DELETE CASCADE,
    enabled boolean NOT NULL,
    bound_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS rankfolio.connection_alert_delivery (
    device_id text NOT NULL REFERENCES rankfolio.connection_alert_device(device_id) ON DELETE CASCADE,
    event_id text NOT NULL,
    attempted_at timestamptz NOT NULL DEFAULT now(),
    sent_at timestamptz,
    PRIMARY KEY(device_id,event_id)
);
COMMIT;

-- Public historical data refresh marker; no brokerage or trading state.
CREATE TABLE IF NOT EXISTS rankfolio.public_history_refresh (
    singleton boolean PRIMARY KEY CHECK (singleton),
    request_id bigint NOT NULL,
    requested_at timestamptz NOT NULL
);
