"""Plan broker orders from confirmed signals and reconciled fills."""
from decimal import Decimal, ROUND_FLOOR

from entry_performance import profit_exit_plan

STRATEGIES = {'V1': ('v1-live', 'three-frame-v1'), 'V2': ('live', 'six-frame-v1')}


def entry_intent(signal, preferences, *, sector, limit_price, buying_power,
                 position_exists, now, activated_at):
    """Return a buy intent for a fresh signal in the single selected cohort."""
    versions = preferences.get('versions', [])
    if not preferences.get('live') or len(versions) != 1 or position_exists:
        return None
    if (signal.get('cohort'), signal.get('entryRules')) != STRATEGIES.get(versions[0]):
        return None
    published = signal['publishedAt']
    if published <= activated_at or not 0 <= now - published <= 900:
        return None
    symbol = signal['symbol']
    if symbol not in preferences.get('symbols', []) and sector not in preferences.get('sectors', []):
        return None
    price = Decimal(str(limit_price))
    cash = Decimal(str(buying_power))
    if not price.is_finite() or price <= 0 or not cash.is_finite() or cash <= 0:
        return None
    if preferences['mode'] == 'shares':
        shares = preferences['shares']
    else:
        budget = Decimal(str(preferences['dollars']))
        if not budget.is_finite() or budget <= 0:
            return None
        shares = int((budget / price).to_integral_value(rounding=ROUND_FLOOR))
    if type(shares) is not int or shares < 1 or shares * price > cash:
        return None
    return dict(signal_id=signal['id'], symbol=symbol, side='BUY', quantity=shares, limit_price=price)


def exit_intent(signal, *, entry_fill, sold_shares, sell_order_pending, daily_bars):
    """Price the exit from actual fills after the buy reaches a terminal state."""
    if sell_order_pending or entry_fill['status'] not in ('FILLED', 'CANCELED', 'EXPIRED'):
        return None
    quantity = Decimal(str(entry_fill['quantity'])) - Decimal(str(sold_shares))
    if not quantity.is_finite() or quantity <= 0 or quantity != quantity.to_integral_value():
        return None
    plan = profit_exit_plan(entry_fill['average_price'], entry_fill['filled_at'],
                            signal['invalidation'], daily_bars)
    if not plan or not plan.get('profitExitPrice'):
        return None
    return dict(signal_id=signal['id'], symbol=signal['symbol'], side='SELL',
                quantity=int(quantity), limit_price=Decimal(str(plan['profitExitPrice'])))
