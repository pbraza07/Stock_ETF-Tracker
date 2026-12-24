"""Private, durable, read-only Schwab market quote cache.

This worker is independent of browser sessions and all signal/order workers.
Only the existing authenticated owner may retrieve their cached market data.
"""
import json
import re
import time
from urllib.request import Request

OWNER = re.compile(r"[0-9a-f]{64}")
SYMBOL = re.compile(r"(?:[A-Z][A-Z0-9.\-]{0,14}|/(?:ES|YM|NQ))")
BASELINE = {"AAPL", "SPY", "QQQ", "/ES", "/YM", "/NQ"}
INTERVAL = 120


def valid_quote(value, now=None):
    now = int(time.time()*1000) if now is None else now
    if not isinstance(value, dict):
        return False
    price, stamp, change = (value.get(k) for k in ("price", "at", "change"))
    import math
    return (type(price) in (int, float) and math.isfinite(price) and price > 0
            and type(stamp) is int and 0 < stamp <= now+5000
            and type(change) in (int, float) and math.isfinite(change))


def checked_owner(owner):
    if not isinstance(owner, str) or not OWNER.fullmatch(owner):
        raise ValueError("Invalid quote cache owner")
    return owner


def symbols_list(symbols):
    return sorted({s for s in symbols if isinstance(s, str) and SYMBOL.fullmatch(s)})


def write(owner, values, requested=False):
    from broker_settings import sql
    owner = checked_owner(owner)
    entries = [{"symbol": symbol, "quote": value} for symbol, value in values.items()
               if SYMBOL.fullmatch(symbol) and valid_quote(value)]
    if not entries:
        return 0
    encoded = json.dumps(entries, allow_nan=False, separators=(",", ":")).encode().hex()
    sql(f"""INSERT INTO rankfolio.schwab_quote_cache(owner_id,symbol,quote,source_ms,observed_at,requested_at)
        SELECT '{owner}',j->>'symbol',j->'quote', (j->'quote'->>'at')::bigint,now(),
               {'now()' if requested else 'NULL'}
        FROM jsonb_array_elements(convert_from(decode('{encoded}','hex'),'UTF8')::jsonb) j
        ON CONFLICT(owner_id,symbol) DO UPDATE SET
          quote=CASE WHEN excluded.source_ms>=schwab_quote_cache.source_ms THEN excluded.quote ELSE schwab_quote_cache.quote END,
          source_ms=greatest(excluded.source_ms,schwab_quote_cache.source_ms),
          observed_at=CASE WHEN excluded.source_ms>=schwab_quote_cache.source_ms THEN now() ELSE schwab_quote_cache.observed_at END,
          requested_at=coalesce(excluded.requested_at,schwab_quote_cache.requested_at);""")
    return len(entries)


def read_cache(owner, symbols):
    from broker_settings import sql
    owner = checked_owner(owner)
    symbols = symbols_list(symbols)
    if not symbols:
        return {}
    wanted = ",".join("'" + s + "'" for s in symbols)
    try:
        return json.loads(sql(f"""SELECT coalesce(json_object_agg(q.symbol,CASE WHEN f.symbol IS NULL THEN q.quote ELSE
              q.quote || jsonb_build_object('instrumentFundamental',jsonb_build_object('fields',f.fields,
                'fieldTimes',f.field_times,'checkedAt',f.checked_ms)) END),'{{}}'::json)
            FROM rankfolio.schwab_quote_cache q LEFT JOIN rankfolio.schwab_fundamental_cache f
              ON f.owner_id=q.owner_id AND f.symbol=q.symbol
            WHERE q.owner_id='{owner}' AND q.symbol IN ({wanted});"""))
    except Exception:
        # Detailed fundamentals must never make ordinary quote-cache reads fail.
        return json.loads(sql(f"""SELECT coalesce(json_object_agg(symbol,quote),'{{}}'::json)
            FROM rankfolio.schwab_quote_cache WHERE owner_id='{owner}' AND symbol IN ({wanted});"""))


def catalog_symbols(read):
    catalog = read(Request("https://rankfolio.onrender.com/market.json"))
    equities = set(catalog["stocks"])
    funds = {s for s, row in catalog.get("funds", {}).items()
             if (row.get("settled") or {}).get("currency", "USD") == "USD"}
    return set(symbols_list(equities | funds | BASELINE))


def refresh_owner(owner, universe):
    from order_worker import quote_grant, rows
    from schwab_live_view import provider
    from schwab_card_quotes import card_equity_quotes, future_quotes
    owner = checked_owner(owner)
    # Popular and most-recently opened symbols first, including dynamic ETF cards.
    recent = rows(f"""SELECT symbol FROM rankfolio.schwab_quote_cache WHERE owner_id='{owner}'
      AND requested_at>now()-interval '14 days' ORDER BY requested_at DESC LIMIT 100""")
    _, token = quote_grant(owner)
    get = provider(token)
    extra = {r["symbol"] for r in recent}
    stocks = symbols_list((universe | extra) - {"/ES", "/YM", "/NQ"})
    priority = sorted(stocks, key=lambda s: (s not in BASELINE, s not in extra, s))
    count = 0
    for i in range(0, len(priority), 50):
        batch = priority[i:i+50]
        count += write(owner, card_equity_quotes(get, {s.replace("-", "/"): s for s in batch}))
        time.sleep(.25)
    count += write(owner, future_quotes(get, {"/ES", "/YM", "/NQ"}))
    return count


def run():
    from order_worker import read, rows
    universe, loaded = set(BASELINE), 0
    print("Schwab background quote refresh started", flush=True)
    while True:
        started = time.monotonic()
        try:
            if time.monotonic()-loaded >= 900 or not loaded:
                try:
                    universe = catalog_symbols(read)
                    loaded = time.monotonic()
                except Exception as error:
                    print("Schwab background catalog retry:", type(error).__name__, flush=True)
            owners = rows("""SELECT owner_id FROM rankfolio.broker_connection b
              WHERE NOT reconnect_required AND EXISTS (SELECT 1 FROM rankfolio.remembered_device d
              WHERE d.owner_id=b.owner_id AND d.expires_at>now())""")
            for record in owners:
                try:
                    n = refresh_owner(record["owner_id"], universe)
                    print(f"Schwab background refresh validated {n} quotes", flush=True)
                except Exception as error:
                    print("Schwab background refresh deferred:", type(error).__name__, flush=True)
        except Exception as error:
            print("Schwab background refresh retry:", type(error).__name__, flush=True)
        time.sleep(max(5, INTERVAL-(time.monotonic()-started)))
