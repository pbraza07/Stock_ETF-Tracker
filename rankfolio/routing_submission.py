"""Reserve a broker submission atomically and persist the returned Schwab ID."""
import json
import re
from decimal import Decimal
from time import monotonic

from broker_settings import sql
from sale_guard import allow_entry
from schwab_orders import ReconciliationRequired, limit_order


def submit_selected_entry(owner, signal_id, cohort, symbol, sector, quantity, price, broker, exit_price, *, ath_verified=False, v2_cash=None):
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
    if version=='V2':
        # V2's limit price makes the maximum execution commitment enforceable.
        if not isinstance(v2_cash,Decimal) or not v2_cash.is_finite() or v2_cash<limit_price*quantity:
            return None
        risk_clause=f"""AND {quantity}=floor(s.v2_dollars/{limit_price})
          AND (SELECT coalesce(max(slots),0) FROM rankfolio.v2_risk_usage WHERE owner_id=s.owner_id)<s.v2_max_positions
          AND (SELECT coalesce(max(unverified),0) FROM rankfolio.v2_risk_usage WHERE owner_id=s.owner_id)=0
          AND (SELECT coalesce(max(committed),0) FROM rankfolio.v2_risk_usage WHERE owner_id=s.owner_id)+{quantity}*{limit_price}<=s.v2_max_exposure
          AND (SELECT coalesce(max(pending),0) FROM rankfolio.v2_risk_usage WHERE owner_id=s.owner_id)+{quantity}*{limit_price}<={v2_cash}"""
        # Acquire the owner row lock BEFORE the INSERT statement snapshot so two
        # concurrent reservations cannot both see the same remaining allocation.
        locked=f"BEGIN; DO $$ BEGIN PERFORM 1 FROM rankfolio.trading_settings WHERE owner_id='{owner}' FOR UPDATE; END $$;"
        end="COMMIT;"
    else:
        risk_clause=f"""AND ((s.sizing_mode='shares' AND s.shares={quantity}) OR
               (s.sizing_mode='dollars' AND floor(s.dollars/{limit_price})={quantity}))"""
        locked=end=""
    if not allow_entry(owner,symbol,broker):return None
    reservation = sql(f"""{locked} WITH input AS (
            SELECT convert_from(decode('{payload}','hex'),'UTF8')::jsonb AS j
        )
        INSERT INTO rankfolio.routing_intent
            (owner_id,signal_id,symbol,side,quantity,limit_price,exit_signal)
        SELECT s.owner_id,i.signal_id,j->>'symbol','BUY',{quantity},{limit_price},i.payload || jsonb_build_object('reservedProfitExitPrice', j->>'reservedProfitExitPrice','buyOrderType','{'LIMIT' if version=='V2' else 'MARKET'}')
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
        if version=='V2':print('V2 entry not reserved: portfolio, cash, or eligibility limit',flush=True)
        return None
    reservation_id = int(reservation)
    # If this call times out or the process dies, the reservation prevents a retry.
    started = monotonic()
    broker_id = broker.submit(symbol, 'BUY', quantity, limit_price if version=='V2' else None)
    if not re.fullmatch('[0-9]+', str(broker_id)):
        raise ReconciliationRequired('Missing broker ID after submission')
    attached = sql(f"""UPDATE rankfolio.routing_intent SET broker_order_id='{broker_id}'
        WHERE id={reservation_id} AND broker_order_id IS NULL RETURNING id;""")
    if not attached:
        raise ReconciliationRequired('Reservation requires reconciliation')
    print(f'Schwab accepted {symbol} buy in {monotonic()-started:.2f}s after reservation',flush=True)
    return broker_id



