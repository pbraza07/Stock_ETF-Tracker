"""Shared live entry-only portfolio risk limits. Never alters or cancels existing orders."""
from decimal import Decimal, InvalidOperation

DEFAULT_TRADE = Decimal("5000")
DEFAULT_CAP = Decimal("20000")
DEFAULT_POSITIONS = 4
MAX_DOLLARS = Decimal("999999999999.99")


def parse_limits(fields):
    def amount(name):
        value = Decimal(fields[name][0])
        if not value.is_finite() or not Decimal("0.01") <= value <= MAX_DOLLARS or value.as_tuple().exponent < -2:
            raise ValueError("Invalid portfolio dollar limit")
        return value
    trade, cap = amount("v2_dollars"), amount("v2_max_exposure")
    slots = int(fields["v2_max_positions"][0])
    if trade > cap or not 1 <= slots <= 100:
        raise ValueError("Invalid portfolio limits")
    return trade, cap, slots


def cash_only(balances):
    """Never substitute margin buying power for cash. Missing cash fails closed."""
    try:
        cash = Decimal(str(balances["cashBalance"]))
        # On cash accounts Schwab reports the trading availability separately.
        for key in ("cashAvailableForTrading", "settledCash"):
            if key in balances:
                available = Decimal(str(balances[key]))
                if not available.is_finite():
                    return Decimal(0)
                cash = min(cash, available)
        return max(Decimal(0), cash) if cash.is_finite() else Decimal(0)
    except (KeyError, InvalidOperation, ValueError, TypeError):
        return Decimal(0)


def filled_cost(order, filled):
    if not filled:
        return Decimal(0)
    try:
        executions = [e for a in order.get("orderActivityCollection", []) if a.get("activityType") == "EXECUTION"
                      for e in a["executionLegs"]]
        qty = [Decimal(str(e["quantity"])) for e in executions]
        price = [Decimal(str(e["price"])) for e in executions]
        if not all(x.is_finite() and x > 0 for x in qty + price) or sum(qty) != filled:
            return None
        return sum(q*p for q,p in zip(qty, price))
    except (KeyError, InvalidOperation, ValueError, TypeError):
        return None

def portfolio_cash_valid(cash, quantity, price):
    return isinstance(cash, Decimal) and cash.is_finite() and cash >= quantity*price


def reservation_clause(alias, quantity, price, enabled, cash=None):
    """Shared SQL eligibility check; caller must lock the owner before INSERT."""
    if enabled:
        if not portfolio_cash_valid(cash, quantity, price):
            raise ValueError("Insufficient verified cash")
        return f"""AND {alias}.portfolio_risk_enabled IS TRUE
          AND {quantity}=floor({alias}.v2_dollars/{price})
          AND (SELECT coalesce(max(slots),0) FROM rankfolio.portfolio_risk_usage WHERE owner_id={alias}.owner_id)<{alias}.v2_max_positions
          AND (SELECT coalesce(max(unverified),0) FROM rankfolio.portfolio_risk_usage WHERE owner_id={alias}.owner_id)=0
          AND (SELECT coalesce(max(committed),0) FROM rankfolio.portfolio_risk_usage WHERE owner_id={alias}.owner_id)+{quantity}*{price}<={alias}.v2_max_exposure
          AND (SELECT coalesce(max(pending),0) FROM rankfolio.portfolio_risk_usage WHERE owner_id={alias}.owner_id)+{quantity}*{price}<={cash}"""
    return f"""AND {alias}.portfolio_risk_enabled IS FALSE
          AND (({alias}.sizing_mode='shares' AND {alias}.shares={quantity}) OR
               ({alias}.sizing_mode='dollars' AND floor({alias}.dollars/{price})={quantity}))"""


def owner_lock(owner):
    import re
    if not re.fullmatch('[0-9a-f]{64}',owner):
        raise ValueError("Invalid owner")
    # Separate statement snapshot after acquiring the settings-row lock.
    return f"BEGIN; DO $$ BEGIN PERFORM 1 FROM rankfolio.trading_settings WHERE owner_id='{owner}' FOR UPDATE; END $$;"


def entry_quantity(settings, price, portfolio_enabled):
    if portfolio_enabled:
        return int(Decimal(str(settings['v2_dollars']))//price)
    return settings['shares'] if settings['sizing_mode']=='shares' else int(Decimal(str(settings['dollars']))//price)
