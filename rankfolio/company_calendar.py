"""Refresh issuer reporting dates for RankFolio's static company panels."""
import concurrent.futures
import html
import json
import re
import subprocess
from datetime import date, datetime, timedelta
from urllib.parse import quote
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
NASDAQ = set("AAPL MSFT NVDA GOOGL GOOG AMZN SPCX META TSLA AVGO ANT WMT SKHY MU AMD ASML COST PLTR CSCO INTC PANW AZN TXN AMGN AMAT NFLX LIN LRCX CRWD GILD PEP QCOM KLAC ARM SHOP TMUS ADI ISRG APP PDD MRVL SBUX STX WDC SNDK MAR ABNB REGN FTNT".split())
ISSUER = {"CCZ": "CMCSA", "BRK-A": "BRK.B", "BRK-B": "BRK.B", "GOOG": "GOOGL"}
DATE = r"\b([A-Z][a-z]+ \d{1,2}, 20\d{2})\b"


def estimated_earnings(ticker, today):
    """Read the upcoming date only from the ticker's dedicated earnings section."""
    url = "https://www.tipranks.com/stocks/" + quote(ticker.lower(), safe="") + "/earnings"
    result = subprocess.run(["curl", "-fsSL", "--max-time", "8", "-A", "Mozilla/5.0", url],
                            capture_output=True)
    if result.returncode:
        return {}
    page = result.stdout.decode(errors="replace")
    block = re.search(r">" + re.escape(ticker) + r" Upcoming Earnings</div>\s*<p[^>]*>(.*?)</p>",
                      page, re.S | re.I)
    if not block:
        return {}
    message = html.unescape(re.sub("<[^>]+>", "", block[1]))
    if not re.search(r"next earnings date", message, re.I):
        return {}
    when = re.search(DATE, message)
    if not when:
        return {}
    try:
        day = datetime.strptime(when[1], "%B %d, %Y").date().isoformat()
    except ValueError:
        return {}
    if day < today:
        return {}
    return {"date": day, "status": "Estimated", "provider": "TipRanks", "source": url, "checked": today}


def yahoo_earnings(ticker, today):
    """Use the issuer's structured earnings calendar; never treat estimates as confirmed."""
    try:
        import yfinance as yf
        result = yf.Ticker(ticker.replace('.', '-')).get_calendar()
        values = result.get("Earnings Date", []) if isinstance(result, dict) else []
        if not isinstance(values, (list, tuple)):
            values = [values]
        start = date.fromisoformat(today)
        days = sorted({v.date() if isinstance(v, datetime) else v if isinstance(v, date) else date.fromisoformat(str(v)[:10]) for v in values if v is not None})
        days = [v for v in days if start <= v <= start + timedelta(days=370)]
        if not days:
            return {}
        record = {"date": days[0].isoformat(), "status": "Estimated", "provider": "Yahoo Finance",
                  "source": "https://finance.yahoo.com/quote/" + quote(ticker.replace('.', '-'), safe='') + "/calendar/", "checked": today}
        if len(days) > 1:
            record["endDate"] = days[-1].isoformat()
        return record
    except Exception:
        return {}


def lookup(ticker, today, cnn=None, use_yahoo=False):
    if use_yahoo:
        result = yahoo_earnings(ticker, today)
        if result:
            return result
    first = "NASDAQ" if ticker in NASDAQ or ticker == "CMCSA" else "NYSE"
    for exchange in (first, "NYSE" if first == "NASDAQ" else "NASDAQ"):
        url = f"https://www.marketbeat.com/stocks/{exchange}/{ticker}/earnings/"
        result = subprocess.run(["curl", "-fsSL", "--max-time", "10", "-A", "Mozilla/5.0", url],
                                capture_output=True)
        if result.returncode:
            continue
        page = result.stdout.decode(errors="replace")
        block = re.search(r">" + re.escape(ticker) + r" Upcoming Earnings</h3>\s*<p[^>]*>(.*?)</(?:p|div)>", page, re.S | re.I)
        if not block:
            continue
        message = html.unescape(re.sub("<[^>]+>", "", block[1])).strip()
        when = re.search(DATE, message)
        if when:
            day = datetime.strptime(when[1], "%B %d, %Y").date().isoformat()
            if day >= today:
                status = "Confirmed" if re.search(r"\b(?:has confirmed|officially announced|has announced)\b", message, re.I) else "Estimated"
                return {"date": day, "status": status, "source": url, "checked": today}
    if cnn and cnn.get("nextDate", "") >= today:
        return {"date": cnn["nextDate"], "status": "Reported", "provider": "CNN Markets",
                "source": cnn["url"], "checked": today}
    return estimated_earnings(ticker, today)


def calendar(symbols, cnn_facts=None, use_yahoo=False):
    seed = ROOT / "earnings.json"
    previous = json.loads(seed.read_text()) if seed.exists() else {}
    today = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    tickers = {ISSUER.get(s, s) for s in symbols}
    cnn_by_issuer = {ISSUER.get(s, s): fact for s, fact in (cnn_facts or {}).items()
                     if fact.get("nextDate")}
    pending = sorted(t for t in tickers if previous.get(t, {}).get("checked") != today or
                     previous.get(t, {}).get("date", "") < today)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for t, result in zip(pending, pool.map(lambda t: lookup(t, today, cnn_by_issuer.get(t), use_yahoo), pending)):
            if result:
                previous[t] = result
            else:
                previous[t] = {**previous.get(t, {}), "lastAttempt": today}
    return previous


if __name__ == "__main__":
    import csv
    with (ROOT.parent / "data/market_snapshot.csv").open() as file:
        facts = ROOT / "cnn_facts.json"
        records = calendar((row["Symbol"] for row in csv.DictReader(file) if row["Type"] == "Stock"), json.loads(facts.read_text()) if facts.exists() else {}, use_yahoo=True)
    today = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    print("Validated earnings dates today:", sum(row.get("checked") == today and row.get("date", "") >= today for row in records.values()))
    (ROOT / "earnings.json").write_text(json.dumps(records, sort_keys=True, indent=1) + "\n")
