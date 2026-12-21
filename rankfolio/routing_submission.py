"""Reserve a broker submission atomically and persist the returned Schwab ID."""
import json
import re
from decimal import Decimal
from time import monotonic

from broker_settings import sql
from schwab_orders import ReconciliationRequired, limit_order


def submit_selected_entry(owner, signal_id, cohort, symbol, sector, quantity, price, broker, exit_price):
    """Called after account, open-position, buying-power and exit-plan checks."""
    if not re.fullmatch('[0-9a-f]{64}', owner):
        raise ValueError('Invalid owner')
    order = limit_order(symbol, 'BUY', quantity, price)
    if cohort not in ('live', 'v1-live'):
        raise ValueError('Invalid signal cohort')
    version = 'V2' if cohort == 'live' else 'V1'
    # Values are encoded as JSON to keep untrusted identifiers out of SQL syntax.
    limit_price = Decimal(order['price'])
    exit_price = limit_order(symbol, 'SELL', quantity, exit_price)['price']
    if Decimal(exit_price) <= limit_price:
        raise ValueError('Profit target must exceed entry limit')
    payload = json.dumps(dict(signal_id=signal_id, symbol=symbol, sector=sector,
                              reservedProfitExitPrice=exit_price)).encode().hex()
    reservation = sql(f"""WITH input AS (
            SELECT convert_from(decode('{payload}','hex'),'UTF8')::jsonb AS j
        )
        INSERT INTO rankfolio.routing_intent
            (owner_id,signal_id,symbol,side,quantity,limit_price,exit_signal)
        SELECT s.owner_id,i.signal_id,j->>'symbol','BUY',{quantity},{limit_price},i.payload || jsonb_build_object('reservedProfitExitPrice', j->>'reservedProfitExitPrice','buyOrderType','MARKET')
        FROM rankfolio.trading_settings s
        JOIN rankfolio.broker_connection b USING(owner_id)
        CROSS JOIN input
        JOIN rankfolio.routing_signal i ON i.signal_id=j->>'signal_id'
        WHERE s.owner_id='{owner}' AND s.enabled_at IS NOT NULL AND NOT b.reconnect_required
          AND '{version}'=ANY(s.versions) AND i.cohort='{cohort}'
          AND i.payload->>'symbol'=j->>'symbol'
          AND i.published_at>s.enabled_at AND i.published_at BETWEEN now()-interval '15 minutes' AND now()
          AND (j->>'symbol'=ANY(s.symbols) OR j->>'sector'=ANY(s.sectors))
          AND ((s.sizing_mode='shares' AND s.shares={quantity}) OR
               (s.sizing_mode='dollars' AND floor(s.dollars/{limit_price})={quantity}))
        ON CONFLICT DO NOTHING RETURNING id;""")
    if not reservation:
        return None
    reservation_id = int(reservation)
    # If this call times out or the process dies, the reservation prevents a retry.
    started = monotonic()
    broker_id = broker.submit(symbol, 'BUY', quantity, None)
    if not re.fullmatch('[0-9]+', str(broker_id)):
        raise ReconciliationRequired('Missing broker ID after submission')
    attached = sql(f"""UPDATE rankfolio.routing_intent SET broker_order_id='{broker_id}'
        WHERE id={reservation_id} AND broker_order_id IS NULL RETURNING id;""")
    if not attached:
        raise ReconciliationRequired('Reservation requires reconciliation')
    print(f'Schwab accepted {symbol} buy in {monotonic()-started:.2f}s after reservation',flush=True)
    return broker_id

