"""Reserve a broker submission atomically and persist the returned Schwab ID."""
import json
import re
from decimal import Decimal
from time import monotonic

from broker_settings import sql
from sale_guard import allow_entry
from v2_risk import reservation_clause, owner_lock, portfolio_cash_valid
from schwab_orders import ReconciliationRequired, limit_order


def submit_selected_entry(owner, signal_id, cohort, symbol, sector, quantity, price, broker, exit_price, *, ath_verified=False, portfolio_enabled=True, portfolio_cash=None):
    """Called after account, open-position, buying-power and exit-plan checks."""
    if not re.fullmatch('[0-9a-f]{64}', owner):
        raise ValueError('Invalid owner')
    order = limit_order(symbol, 'BUY', quantity, price)
    if cohort not in ('live', 'v1-live', 'v3-live', 'v4-live'):
        raise ValueError('Invalid signal cohort')
    if ath_verified is not True:return None
    version = {'live':'V2','v1-live':'V1','v3-live':'V3','v4-live':'V4'}[cohort]
    # Values are encoded as JSON to keep untrusted identifiers out of SQL syntax.
    limit_price = Decimal(order['price'])
    exit_price = limit_order(symbol, 'SELL', quantity, exit_price)['price']
    if Decimal(exit_price) <= limit_price:
        raise ValueError('Profit target must exceed entry limit')
    payload = json.dumps(dict(signal_id=signal_id, symbol=symbol, sector=sector,
                              reservedProfitExitPrice=exit_price)).encode().hex()
    if portfolio_enabled and not portfolio_cash_valid(portfolio_cash, quantity, limit_price):
        return None
    risk_clause=reservation_clause('s',quantity,limit_price,portfolio_enabled,portfolio_cash)
    locked=owner_lock(owner)
    end="COMMIT;"
    if not allow_entry(owner,symbol,broker):return None
    reservation = sql(f"""{locked} WITH input AS (
            SELECT convert_from(decode('{payload}','hex'),'UTF8')::jsonb AS j
        )
        INSERT INTO rankfolio.routing_intent
            (owner_id,signal_id,symbol,side,quantity,limit_price,exit_signal)
        SELECT s.owner_id,i.signal_id,j->>'symbol','BUY',{quantity},{limit_price},i.payload || jsonb_build_object('reservedProfitExitPrice', j->>'reservedProfitExitPrice','buyOrderType','{'LIMIT' if portfolio_enabled else 'MARKET'}')
        FROM (SELECT * FROM rankfolio.trading_settings WHERE owner_id='{owner}' FOR UPDATE) s
        JOIN rankfolio.broker_connection b USING(owner_id)
        CROSS JOIN input
        JOIN rankfolio.routing_signal i ON i.signal_id=j->>'signal_id'
        WHERE s.owner_id='{owner}' AND s.enabled_at IS NOT NULL AND NOT b.reconnect_required
          AND NOT EXISTS (SELECT 1 FROM rankfolio.sale_days sd WHERE sd.owner_id=s.owner_id AND sd.ticker=translate((j->>'symbol'),'-/','..') AND sd.sold_on=(now() AT TIME ZONE 'America/New_York')::date)
          AND (i.published_at AT TIME ZONE 'America/New_York')::date=(now() AT TIME ZONE 'America/New_York')::date
          AND (to_timestamp(coalesce((i.payload->>'barAt')::bigint,(i.payload->>'publishedAt')::bigint)) AT TIME ZONE 'America/New_York')::date=(now() AT TIME ZONE 'America/New_York')::date
          AND i.cohort='{cohort}' AND (
              ('{version}'='V4' AND s.v4_live_enabled_at IS NOT NULL AND i.payload->>'ownerId'=s.owner_id
               AND i.payload->>'entryRules'='v4-precision-1' AND (i.payload->>'score')::numeric BETWEEN 65 AND 100
               AND to_timestamp((i.payload->>'barAt')::bigint)>greatest(s.enabled_at,s.v4_live_enabled_at,now()-interval '15 minutes')
               AND to_timestamp((i.payload->>'detected')::bigint)>now()-interval '3 minutes'
               AND to_timestamp((i.payload->>'cutoff')::bigint)>now()
               AND {limit_price}::numeric<=(i.payload->>'reference')::numeric) OR
              ('{version}' IN ('V1','V2') AND '{version}'=ANY(s.versions)) OR
              ('{version}'='V3' AND s.v3_live_enabled_at IS NOT NULL
               AND i.payload->>'ownerId'=s.owner_id AND i.payload->>'entryRules'='v3-composite-1'
               AND i.published_at>s.v3_live_enabled_at AND i.published_at>now()-interval '3 minutes'
               AND to_timestamp((i.payload->>'barAt')::bigint)>greatest(s.enabled_at,s.v3_live_enabled_at)
               AND (i.payload->>'score')::int>=75))
          AND i.payload->>'symbol'=j->>'symbol'
          AND i.published_at>s.enabled_at AND i.published_at BETWEEN now()-interval '15 minutes' AND now()
          AND (j->>'symbol'=ANY(s.symbols) OR j->>'sector'=ANY(s.sectors))
          {risk_clause}
        ON CONFLICT DO NOTHING RETURNING id; {end}""")
    if not reservation:
        if portfolio_enabled:print('Portfolio entry not reserved: shared capital, cash, slot, or eligibility limit',flush=True)
        return None
    reservation_id = int(reservation)
    # If this call times out or the process dies, the reservation prevents a retry.
    started = monotonic()
    broker_id = broker.submit(symbol, 'BUY', quantity, limit_price if portfolio_enabled else None)
    if not re.fullmatch('[0-9]+', str(broker_id)):
        raise ReconciliationRequired('Missing broker ID after submission')
    attached = sql(f"""UPDATE rankfolio.routing_intent SET broker_order_id='{broker_id}'
        WHERE id={reservation_id} AND broker_order_id IS NULL RETURNING id;""")
    if not attached:
        raise ReconciliationRequired('Reservation requires reconciliation')
    print(f'Schwab accepted {symbol} buy in {monotonic()-started:.2f}s after reservation',flush=True)
    return broker_id



