from __future__ import annotations

import csv
import io
import json
import re
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import pandas as pd
import requests

from persistence import format_et, now_et
from providers.nasdaq import NasdaqScreenerProvider

OUT = BASE_DIR / "data" / "default_universe.csv"
ETF_FILE = BASE_DIR / "data" / "etf_allowlist.csv"
UNIVERSE_META_OUT = BASE_DIR / "data" / "universe_metadata.json"
UNIVERSE_HISTORY_OUT = BASE_DIR / "data" / "universe_change_history.json"
MIN_MARKET_CAP = 100_000_000_000.0
NASDAQ_URL = "https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&offset=0&download=true"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/151 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Origin": "https://www.nasdaq.com",
    "Referer": "https://www.nasdaq.com/market-activity/stocks/screener",
}


def _parse_market_cap(value) -> float | None:
    if value is None or pd.isna(value):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().upper().replace("$", "").replace(",", "")
    if not text or text in {"N/A", "NA", "NONE", "--"}:
        return None
    mult = 1.0
    if text.endswith("T"):
        mult, text = 1e12, text[:-1]
    elif text.endswith("B"):
        mult, text = 1e9, text[:-1]
    elif text.endswith("M"):
        mult, text = 1e6, text[:-1]
    elif text.endswith("K"):
        mult, text = 1e3, text[:-1]
    try:
        return float(text) * mult
    except ValueError:
        return None


def _symbol(symbol: str) -> str:
    return str(symbol).strip().upper().replace("/", "-").replace(".", "-")


def _looks_like_non_stock(name: str) -> bool:
    text = f" {str(name).lower()} "
    phrases = [
        " warrant", " warrants", " right ", " rights ", " units", " unit ",
        " notes due ", " note due ", " senior notes", " subordinated notes", " subordinated debentures", " exchangeable debentures",
        " preferred stock", " preferred shares", " preferred securities", " preferred depositary", " non-cumulative preferred",
        " preference shares", " preference stock", " interest in preferred", " interest in a share of preferred", " exchange traded note",
    ]
    return any(p in text for p in phrases)


def _normalize_frame(df: pd.DataFrame, source: str) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    cols = {str(c).strip().lower(): c for c in df.columns}
    sym_col = cols.get("symbol")
    name_col = cols.get("name") or cols.get("security name")
    cap_col = cols.get("marketcap") or cols.get("market cap")
    sector_col = cols.get("sector") or cols.get("industry")
    industry_col = cols.get("industry")
    if not sym_col or not name_col or not cap_col:
        return pd.DataFrame()

    out = pd.DataFrame()
    out["SourceSymbol"] = df[sym_col].astype(str).str.strip().str.upper()
    out["Symbol"] = out["SourceSymbol"].map(_symbol)
    out["Name"] = df[name_col].astype(str).str.strip()
    out["MarketCap"] = df[cap_col].map(_parse_market_cap)
    out["Sector"] = df[sector_col].astype(str).str.strip() if sector_col else "Unknown"
    out["Industry"] = df[industry_col].astype(str).str.strip() if industry_col else "Unknown"
    out["Type"] = "Stock"
    out["Source"] = source
    out = out[out["Symbol"].ne("") & out["MarketCap"].notna()]
    out = out[out["MarketCap"] > MIN_MARKET_CAP]
    out = out[~out["Name"].map(_looks_like_non_stock)]
    return out.drop_duplicates("Symbol", keep="first")


def fetch_nasdaq() -> pd.DataFrame:
    response = requests.get(NASDAQ_URL, headers=HEADERS, timeout=60)
    response.raise_for_status()
    payload = response.json()
    data = payload.get("data") or {}
    rows = (data.get("table") or {}).get("rows") or data.get("rows") or []
    if not rows:
        raise RuntimeError("Nasdaq screener returned no rows")
    return _normalize_frame(pd.DataFrame(rows), "Nasdaq Stock Screener")


ALTERNATE_SOURCE = "Yahoo Finance US Stock Screener"
# BAC PrB is a depositary interest in preferred stock, not common stock.
# Issuer filing: https://www.sec.gov/Archives/edgar/data/70858/000007085826000353/R1.htm
VERIFIED_NON_COMMON = {"CCZ", "BAC-PB", "BAC-PE", "BAC-PK", "BAC-PL", "BAC-PM", "BAC-PN", "BAC-PO", "BAC-PP", "BAC-PQ", "BAC-PS", "BML-PG", "BML-PH", "BML-PJ", "BML-PL", "JPM-PC", "JPM-PD", "JPM-PJ", "JPM-PK", "JPM-PL", "JPM-PM"}

# SEC issuer filing https://www.sec.gov/Archives/edgar/data/19617/000001961726000119/jpm-20260421.htm
# confirms the JPM PR C/D/J/K/L/M depositary preferred classes.
def directory_non_common():
    """Use exchange listing names to classify non-common Yahoo screener rows."""
    excluded = set(VERIFIED_NON_COMMON)
    for filename in ("nasdaqlisted.txt", "otherlisted.txt"):
        try:
            response = requests.get("https://www.nasdaqtrader.com/dynamic/SymDir/"+filename, timeout=15)
            response.raise_for_status()
            rows = list(csv.DictReader(io.StringIO(response.text), delimiter="|"))
            if len(rows) < 500 or not any("File Creation Time" in str(row) for row in rows[-2:]):
                raise ValueError("Incomplete exchange directory")
            for row in rows:
                name = row.get("Security Name") or ""
                if not (_looks_like_non_stock(name) or row.get("ETF") == "Y" or row.get("Test Issue") == "Y"):
                    continue
                for key in ("Symbol", "ACT Symbol", "CQS Symbol", "NASDAQ Symbol", "Nasdaq Symbol"):
                    raw = (row.get(key) or "").strip()
                    if not raw:
                        continue
                    excluded.add(_symbol(raw))
                    # Exchange preferred suffixes such as JPMpC, JPM^C or JPM PR C
                    # become Yahoo's JPM-PC. Apply only to classified instruments.
                    match = re.fullmatch(r"([A-Z][A-Z0-9]{0,5})(?:p|\^| PR |\.PR\.?|\$|-P?)([A-Z])", raw)
                    if match:
                        excluded.add(match[1]+"-P"+match[2])
        except (requests.RequestException, ValueError, TypeError) as exc:
            print(f"Exchange directory {filename} unavailable: {type(exc).__name__}; using verified issuer exclusions")
    return excluded


def fetch_alternate_universe(existing: pd.DataFrame, prior_symbols: set[str]) -> pd.DataFrame:
    """Verify a complete current US-listed equity screen, never restamp cached rows."""
    import yfinance as yf
    query = yf.EquityQuery("and", [
        yf.EquityQuery("is-in", ["exchange", "NMS", "NGM", "NCM", "NYQ", "ASE", "BTS", "PCX"]),
        yf.EquityQuery("gt", ["intradaymarketcap", MIN_MARKET_CAP]),
    ])
    rows = []
    expected = None
    for offset in range(0, 1500, 250):
        page = yf.screen(query, offset=offset, size=250, sortField="ticker", sortAsc=True)
        quotes = page.get("quotes") or []
        total = page.get("total")
        if not isinstance(total, int) or total <= 0 or (expected is not None and total != expected):
            raise RuntimeError("Alternate screener did not return a stable total")
        expected = total
        rows.extend(quotes)
        if len(rows) >= expected:
            break
        if not quotes or len(quotes) < 250:
            raise RuntimeError("Incomplete alternate screener page")
    if len(rows) != expected or len({r.get("symbol") for r in rows}) != expected:
        raise RuntimeError("Alternate screener coverage or pagination mismatch")
    previous = _map(existing)
    excluded = directory_non_common()
    result = []
    for row in rows:
        symbol = _symbol(row.get("symbol") or "")
        prior = previous.get(symbol, {})
        name = row.get("longName") or row.get("shortName") or prior.get("Name") or symbol
        if symbol in excluded or _looks_like_non_stock(name) or row.get("quoteType") in {"ETF", "MUTUALFUND", "BOND", "INDEX", "OPTION", "FUTURE"}:
            continue
        cap = _parse_market_cap(row.get("marketCap"))
        if symbol and (row.get("currency") != "USD" or row.get("quoteType") != "EQUITY" or cap is None):
            # Screener responses can omit details; verify missing fields from the exact listing.
            info = yf.Ticker(row["symbol"]).get_info()
            if _symbol(info.get("symbol", "")) != symbol:
                raise RuntimeError(f"Alternate identity mismatch: {symbol}")
            row = {**row, **{k: v for k, v in info.items() if v is not None}}
            name = info.get("longName") or info.get("shortName") or name
            if _looks_like_non_stock(name) or info.get("quoteType") in {"ETF", "MUTUALFUND", "BOND", "INDEX", "OPTION", "FUTURE"}:
                continue
            cap = _parse_market_cap(row.get("marketCap"))
        if not symbol or row.get("currency") != "USD" or row.get("quoteType") != "EQUITY" or cap is None:
            raise RuntimeError(f"Unverified stock identity, currency or market capitalization: {symbol}")
        if cap <= MIN_MARKET_CAP:
            # A verified listing can cross the threshold between screen and quote.
            continue
        if _looks_like_non_stock(name):
            continue
        result.append(dict(Symbol=symbol, Name=prior.get("Name") or name,
                           Sector=prior.get("Sector") or row.get("sector") or "Unknown",
                           Industry=prior.get("Industry") or row.get("industry") or "Unknown",
                           Type="Stock", MarketCap=cap, Source=ALTERNATE_SOURCE,
                           SourceSymbol=row["symbol"]))
    stocks = pd.DataFrame(result)
    current = set(stocks["Symbol"]) if not stocks.empty else set()
    if not current or len(current) != len(stocks) or (prior_symbols and (
            len(current & prior_symbols) < .85 * len(prior_symbols) or
            len(current) > 1.25 * len(prior_symbols))):
        raise RuntimeError("Alternate screener failed prior-universe coverage comparison")
    # Independently check removals so an omitted qualifying stock cannot silently disappear.
    for symbol in sorted(prior_symbols - current):
        if symbol in excluded:
            continue
        info = yf.Ticker(symbol).get_info()
        if _symbol(info.get("symbol", "")) != symbol:
            raise RuntimeError(f"Could not verify alternate removal identity of {symbol}")
        name = info.get("longName") or info.get("shortName") or previous.get(symbol, {}).get("Name", "")
        if symbol in excluded or _looks_like_non_stock(name) or info.get("quoteType") in {"ETF", "MUTUALFUND", "BOND", "INDEX", "OPTION", "FUTURE"}:
            continue
        cap = _parse_market_cap(info.get("marketCap"))
        if info.get("currency") != "USD" or cap is None:
            raise RuntimeError(f"Could not verify alternate removal of {symbol}")
        if cap > MIN_MARKET_CAP:
            if info.get("quoteType") != "EQUITY" or info.get("exchange") not in {"NMS", "NGM", "NCM", "NYQ", "ASE", "BTS", "PCX"}:
                raise RuntimeError(f"Could not verify qualifying listing of {symbol}")
            prior = previous.get(symbol, {})
            stocks.loc[len(stocks)] = dict(Symbol=symbol, Name=prior.get("Name") or name, Sector=prior.get("Sector") or info.get("sector") or "Unknown", Industry=prior.get("Industry") or info.get("industry") or "Unknown", Type="Stock", MarketCap=cap, Source=ALTERNATE_SOURCE, SourceSymbol=info["symbol"])
    return stocks


def _map(df: pd.DataFrame) -> dict:
    if df is None or df.empty or "Symbol" not in df.columns:
        return {}
    copy = df.copy()
    copy["Symbol"] = copy["Symbol"].astype(str).str.upper().str.strip()
    return copy.set_index("Symbol", drop=False).to_dict(orient="index")


def add_analyst_ratings(stocks: pd.DataFrame, existing: pd.DataFrame) -> pd.DataFrame:
    old = _map(existing)
    stamp = format_et(now_et())
    rating_refresh_succeeded = False
    try:
        rating_map = NasdaqScreenerProvider(timeout=60).get_stock_rating_map(stocks["Symbol"].tolist())
        rating_refresh_succeeded = True
        print(f"Loaded Nasdaq analyst consensus for {len(rating_map):,} stock symbols")
    except Exception as exc:
        print(f"Nasdaq analyst-rating refresh failed; prior ratings will be preserved where possible: {exc}")
        rating_map = {}

    ratings, sources, updated = [], [], []
    for symbol in stocks["Symbol"]:
        prior = old.get(symbol, {})
        if symbol in rating_map:
            ratings.append(rating_map[symbol])
            sources.append("Nasdaq Stock Screener analyst consensus")
            updated.append(stamp)
        elif rating_refresh_succeeded:
            ratings.append("Not Rated")
            sources.append("Nasdaq Stock Screener — no consensus rating returned")
            updated.append(stamp)
        else:
            prior_rating = str(prior.get("Analyst Rating") or "").strip()
            if prior_rating and prior_rating.lower() not in {"nan", "none"}:
                ratings.append(prior_rating)
                sources.append(prior.get("Rating Source") or "Nasdaq Stock Screener analyst consensus")
                updated.append(prior.get("Rating Updated ET") or "—")
            else:
                ratings.append("Not Rated")
                sources.append("Nasdaq Stock Screener — no consensus rating returned")
                updated.append("—")
    stocks = stocks.copy()
    stocks["Analyst Rating"] = ratings
    stocks["Rating Source"] = sources
    stocks["Rating Updated ET"] = updated
    return stocks


def load_etfs(existing: pd.DataFrame) -> pd.DataFrame:
    symbols = pd.read_csv(ETF_FILE)["Symbol"].astype(str).str.strip().str.upper().drop_duplicates().tolist()
    old = _map(existing)
    provider = NasdaqScreenerProvider(timeout=60)
    try:
        genuine_etf_ratings = provider.get_etf_rating_map(symbols)
    except Exception:
        genuine_etf_ratings = {}
    stamp = format_et(now_et())

    rows = []
    for symbol in symbols:
        meta = old.get(symbol, {})
        if symbol in genuine_etf_ratings:
            rating = genuine_etf_ratings[symbol]
            source = "Nasdaq ETF Screener analyst field"
            rating_updated = stamp
        else:
            prior_rating = str(meta.get("Analyst Rating") or "").strip()
            prior_source = str(meta.get("Rating Source") or "")
            if prior_rating and prior_rating.lower() not in {"nan", "none", "not rated"} and "Nasdaq ETF Screener analyst field" in prior_source:
                rating = prior_rating
                source = prior_source
                rating_updated = meta.get("Rating Updated ET") or "—"
            else:
                rating = "Not Rated"
                source = "Nasdaq ETF Screener — no stock-style analyst consensus"
                rating_updated = "—"
        rows.append({
            "Symbol": symbol,
            "Name": meta.get("Name") or symbol,
            "Sector": meta.get("Sector") or "ETF / Fund",
            "Industry": meta.get("Industry") or "ETF / Fund",
            "Type": "ETF",
            "MarketCap": pd.NA,
            "Analyst Rating": rating,
            "Rating Source": source,
            "Rating Updated ET": rating_updated,
            "Source": "User ETF allowlist",
            "SourceSymbol": symbol,
        })
    return pd.DataFrame(rows)


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _history_event_key(event: dict) -> tuple:
    return (
        str(event.get("occurred_at_et") or ""),
        str(event.get("change_type") or ""),
        str(event.get("symbol") or "").upper(),
        str(event.get("from") or ""),
        str(event.get("to") or ""),
    )


def _append_history_events(history: list[dict], events: list[dict]) -> list[dict]:
    """Append new events without pruning any historical records."""
    output = [dict(item) for item in history if isinstance(item, dict)]
    known = {_history_event_key(item) for item in output}
    for event in events:
        if not isinstance(event, dict):
            continue
        key = _history_event_key(event)
        if key in known:
            continue
        output.append(dict(event))
        known.add(key)
    output.sort(key=lambda item: str(item.get("occurred_at_et") or ""))
    return output


def _metadata_events(metadata: dict, name_map: dict | None = None) -> list[dict]:
    """Convert one universe refresh metadata payload into durable change events."""
    if not isinstance(metadata, dict):
        return []
    stamp = str(metadata.get("refreshed_at_et") or "").strip()
    display = str(metadata.get("refreshed_at_display_et") or "").strip()
    if not stamp:
        return []

    names = name_map or {}
    source = str(metadata.get("source") or "Nasdaq Stock Screener")
    events: list[dict] = []

    for symbol in metadata.get("added_symbols") or []:
        sym = str(symbol or "").upper().strip()
        if not sym:
            continue
        info = names.get(sym, {}) or {}
        events.append({
            "occurred_at_et": stamp,
            "occurred_at_display_et": display,
            "first_detected_at_et": stamp,
            "first_detected_display_et": display,
            "change_type": "Stock Added",
            "symbol": sym,
            "name": str(info.get("Name") or sym),
            "from": "Outside >$100B universe",
            "to": "Included >$100B universe",
            "source": source,
        })

    for symbol in metadata.get("removed_symbols") or []:
        sym = str(symbol or "").upper().strip()
        if not sym:
            continue
        info = names.get(sym, {}) or {}
        events.append({
            "occurred_at_et": stamp,
            "occurred_at_display_et": display,
            "first_detected_at_et": stamp,
            "first_detected_display_et": display,
            "change_type": "Stock Removed",
            "symbol": sym,
            "name": str(info.get("Name") or sym),
            "from": "Included >$100B universe",
            "to": "Outside >$100B universe",
            "source": source,
        })

    for change in metadata.get("analyst_rating_changes") or []:
        if not isinstance(change, dict):
            continue
        sym = str(change.get("symbol") or "").upper().strip()
        if not sym:
            continue
        events.append({
            "occurred_at_et": stamp,
            "occurred_at_display_et": display,
            "first_detected_at_et": stamp,
            "first_detected_display_et": display,
            "change_type": "Analyst Rating",
            "symbol": sym,
            "name": str(change.get("name") or (names.get(sym, {}) or {}).get("Name") or sym),
            "from": str(change.get("from") or "Not Rated"),
            "to": str(change.get("to") or "Not Rated"),
            "source": source,
        })
    return events


def main() -> None:
    try:
        existing = pd.read_csv(OUT) if OUT.exists() else pd.DataFrame()
    except Exception:
        existing = pd.DataFrame()

    prior_universe_meta = _read_json(UNIVERSE_META_OUT, {})
    universe_history = _read_json(UNIVERSE_HISTORY_OUT, [])
    if not isinstance(universe_history, list):
        universe_history = []

    prior_stock_symbols: set[str] = set()
    if not existing.empty and "Symbol" in existing.columns:
        type_series = existing.get("Type", pd.Series("", index=existing.index)).astype(str).str.upper().str.strip()
        source_series = existing.get("Source", pd.Series("", index=existing.index)).astype(str).str.lower()
        prior_mask = type_series.eq("STOCK") & source_series.str.contains("nasdaq|yahoo finance us stock screener", regex=True, na=False)
        prior_stock_symbols = set(existing.loc[prior_mask, "Symbol"].astype(str).str.upper().str.strip())

    refresh_started = now_et()
    # A provider outage must not remove valid members or block downstream ranking.
    # Keep the last verified CSV and its original membership/ratings timestamp.
    last_error = None
    universe_source = "Nasdaq Stock Screener"
    alternate_only = "--alternate-only" in sys.argv
    for attempt in (range(1, 4) if not alternate_only else ()):
        try:
            stocks = fetch_nasdaq()
            if stocks.empty or (prior_stock_symbols and len(stocks) < 0.7 * len(prior_stock_symbols)):
                raise RuntimeError("Nasdaq returned an empty or unusually incomplete stock universe")
            break
        except (requests.RequestException, RuntimeError, ValueError) as exc:
            last_error = exc
            print(f"Nasdaq universe attempt {attempt}/3 failed: {exc}")
            if attempt < 3:
                time.sleep(5 * attempt)
    else:
        try:
            for alternate_attempt in range(2):
                try:
                    stocks = fetch_alternate_universe(existing, prior_stock_symbols)
                    break
                except Exception:
                    if alternate_attempt:
                        raise
                    time.sleep(3)
            universe_source = ALTERNATE_SOURCE
            print("::warning::Nasdaq unavailable; verified alternate stock membership. Prior analyst ratings retain original timestamps.")
        except Exception as alternate_error:
            print(f"Alternate stock universe unavailable: {alternate_error}")
            required = {"Symbol", "Name", "Type", "MarketCap", "Source"}
            if (not required.issubset(existing.columns) or not prior_stock_symbols
                    or not isinstance(prior_universe_meta, dict)
                    or not prior_universe_meta.get("refreshed_at_et")
                    or prior_universe_meta.get("stock_count") != len(prior_stock_symbols)):
                raise RuntimeError("No verified prior universe is available; refusing to publish incomplete membership") from last_error
            status = dict(prior_universe_meta, last_attempt_at_et=refresh_started.isoformat(),
                          last_attempt_status="fallback",
                          last_attempt_reason="Nasdaq unavailable or incomplete; retained last verified stock universe and analyst ratings",
                          alternate_error=str(alternate_error)[:300])
            UNIVERSE_META_OUT.write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
            print("::warning::Nasdaq refresh failed after three attempts. Continuing with last verified universe; membership date unchanged.")
            return
    print(f"Loaded {len(stocks):,} stocks above $100B from {universe_source}")

    if universe_source == ALTERNATE_SOURCE:
        prior = _map(existing)
        for field, default in [("Analyst Rating", "Not Rated"), ("Rating Source", "Unavailable"), ("Rating Updated ET", "—")]:
            stocks[field] = [prior.get(symbol, {}).get(field) or default for symbol in stocks["Symbol"]]
        # The equity screen does not verify ETF ratings or membership; retain the allowlist rows.
        etfs = existing.loc[existing["Type"].astype(str).str.upper().eq("ETF")].copy()
        expected_etfs = set(pd.read_csv(ETF_FILE)["Symbol"].astype(str).str.upper().str.strip())
        if set(etfs["Symbol"]) != expected_etfs:
            etfs = load_etfs(existing)
    else:
        stocks = add_analyst_ratings(stocks, existing)
        etfs = load_etfs(existing)
    stocks = stocks[~stocks["Symbol"].isin(set(etfs["Symbol"]))].sort_values("MarketCap", ascending=False, na_position="last")
    etfs = etfs.sort_values("Symbol")
    out = pd.concat([stocks, etfs], ignore_index=True)
    cols = [
        "Symbol", "Name", "Sector", "Industry", "Type", "MarketCap",
        "Analyst Rating", "Rating Source", "Rating Updated ET", "Source", "SourceSymbol",
    ]
    for col in cols:
        if col not in out.columns:
            out[col] = pd.NA
    tmp = OUT.with_suffix(".tmp")
    out[cols].to_csv(tmp, index=False)
    tmp.replace(OUT)

    current_stock_symbols = set(stocks["Symbol"].astype(str).str.upper().str.strip())
    added_symbols = sorted(current_stock_symbols - prior_stock_symbols)
    removed_symbols = sorted(prior_stock_symbols - current_stock_symbols)

    old_map = _map(existing)
    new_map = _map(stocks)
    analyst_rating_changes = []
    for symbol in sorted(current_stock_symbols & prior_stock_symbols):
        old_rating = str((old_map.get(symbol, {}) or {}).get("Analyst Rating") or "Not Rated").strip() or "Not Rated"
        new_rating = str((new_map.get(symbol, {}) or {}).get("Analyst Rating") or "Not Rated").strip() or "Not Rated"
        if old_rating.lower() in {"nan", "none"}:
            old_rating = "Not Rated"
        if new_rating.lower() in {"nan", "none"}:
            new_rating = "Not Rated"
        if old_rating != new_rating:
            analyst_rating_changes.append({
                "symbol": symbol,
                "name": str((new_map.get(symbol, {}) or {}).get("Name") or symbol),
                "from": old_rating,
                "to": new_rating,
            })

    universe_meta = {
        "last_attempt_at_et": refresh_started.isoformat(),
        "last_attempt_status": "alternate" if universe_source == ALTERNATE_SOURCE else "success",
        "last_attempt_reason": "Nasdaq unavailable; alternate screener verified membership" if universe_source == ALTERNATE_SOURCE else "Nasdaq membership verified",
        "refreshed_at_et": refresh_started.isoformat(),
        "refreshed_at_display_et": format_et(refresh_started),
        "timezone": "America/New_York",
        "source": universe_source,
        "stock_market_cap_rule": "> $100B",
        "stock_count": int(len(stocks)),
        "etf_count": int(len(etfs)),
        "added_count": int(len(added_symbols)),
        "removed_count": int(len(removed_symbols)),
        "added_symbols": added_symbols,
        "removed_symbols": removed_symbols,
        "analyst_rating_change_count": int(len(analyst_rating_changes)),
        "analyst_rating_changes": analyst_rating_changes,
    }
    UNIVERSE_META_OUT.write_text(json.dumps(universe_meta, indent=2) + "\n", encoding="utf-8")

    # Keep the full history forever. On the first v5.9.70 run, also migrate
    # whatever changes are still present in the immediately prior metadata file.
    prior_name_map = _map(existing)
    universe_history = _append_history_events(
        universe_history,
        _metadata_events(prior_universe_meta, prior_name_map),
    )
    universe_history = _append_history_events(
        universe_history,
        _metadata_events(universe_meta, {**prior_name_map, **_map(stocks)}),
    )
    UNIVERSE_HISTORY_OUT.write_text(
        json.dumps(universe_history, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Universe written: {OUT} ({len(stocks):,} stocks + {len(etfs):,} CSV ETFs = {len(out):,})")
    print(
        f"Universe membership changes: +{len(added_symbols):,} / -{len(removed_symbols):,} "
        f"at {universe_meta['refreshed_at_display_et']}"
    )
    if analyst_rating_changes:
        print("Analyst rating changes: " + "; ".join(
            f"{x['symbol']} {x['from']} -> {x['to']}" for x in analyst_rating_changes
        ))
    else:
        print("Analyst rating changes: none")
    print(f"Historical universe/rating change events retained: {len(universe_history):,}")


if __name__ == "__main__":
    main()
