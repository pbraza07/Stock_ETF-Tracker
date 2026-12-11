"""Run one routing cycle using durable order reservations.

The store must atomically reserve intents and persist broker IDs. An unresolved
reservation blocks a second submission until broker history resolves it.
"""
from order_intents import entry_intent, exit_intent


def submit_reserved(store, broker, intent):
    reservation = store.reserve(intent)
    if reservation is None:
        return
    # Once reserved, any exception leaves the intent available for reconciliation.
    order_id = broker.submit(intent['symbol'], intent['side'],
                             intent['quantity'], intent['limit_price'])
    store.attach_broker_id(reservation, order_id)


def route_cycle(store, broker, market, signals, preferences, activated_at, now):
    """Reconcile working orders and then evaluate exits and fresh entries."""
    for order in store.working_orders():
        order_id = order.get('broker_order_id')
        if order_id is None:
            order_id = broker.find_reserved_order(order)
            if order_id is None:
                continue
            store.attach_broker_id(order['id'], order_id)
        store.apply_broker_order(order['id'], broker.read(order_id))

    if not preferences.get('live'):
        return

    for position in store.exit_candidates():
        signal = position['signal']
        intent = exit_intent(
            signal, entry_fill=position['entry_fill'],
            sold_shares=position['sold_shares'],
            sell_order_pending=position['sell_order_pending'],
            daily_bars=market.daily_bars(signal['symbol']),
        )
        if intent:
            submit_reserved(store, broker, intent)

    for signal in signals:
        symbol = signal['symbol']
        if store.blocks_entry(symbol) or broker.blocks_entry(symbol):
            continue
        quote = market.entry_quote(symbol)
        if not quote:
            continue
        intent = entry_intent(
            signal, preferences, sector=quote['sector'],
            limit_price=quote['limit_price'], buying_power=broker.buying_power(),
            position_exists=False, activated_at=activated_at, now=now,
        )
        if intent:
            submit_reserved(store, broker, intent)
