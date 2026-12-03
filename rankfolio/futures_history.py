"""Front-month index futures price history and calendar-year price growth."""
import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from price_history import download, observations
from long_history import extend_price_history
from quotes import FUTURES

BASELINE = Path(__file__).with_name("futures_history.json.gz")
ZONE = ZoneInfo("America/New_York")


def add_calendar(record, monthly):
    trade = datetime.fromisoformat(record.get("sessionDate") or record["trade"]).date()
    end_year = trade.year - 1
    zone = ZoneInfo(record["tz"])
    record["series"]["20Y"] = extend_price_history(record, monthly)
    ends = {}
    for stamp, price in (*monthly, *record["series"]["20Y"]):
        day = datetime.fromtimestamp(stamp, zone).date()
        if day.month == 12 and day.year <= end_year:
            ends[day.year] = price
    record["annualReturns"] = {year: 100 * (ends[year] / ends[year-1] - 1)
                               for year in range(end_year-19, end_year+1)
                               if year in ends and year-1 in ends and ends[year-1] > 0}
    return record


def snapshot(root):
    symbol = root + "=F"
    daily = download(symbol, "10y", "1d")
    bars = observations(daily)
    intraday = observations(download(symbol, "5d", "5m"))
    monthly = observations(download(symbol, "max", "1mo"))
    def local(point):
        return datetime.fromtimestamp(point[0], ZONE)
    def session(point):
        stamp = local(point)
        return stamp.date() + timedelta(days=int(stamp.hour >= 18))
    trade = session(intraday[-1])
    day_points = [p for p in intraday if session(p) == trade]
    completed = [p for p in bars if local(p).date() < trade]
    previous, last = completed[-2:]
    def window(days):
        return [p for p in bars if local(p).date() >= trade - timedelta(days=days)]
    def group(rows, key):
        return list({key(local(p)): p for p in rows}.values())
    series = {"1D": day_points, "5D": intraday, "1W": window(6), "1M": window(30),
              "1Y": window(366), "5Y": group(window(1826), lambda d: d.isocalendar()[:2]),
              "10Y": group(bars, lambda d: (d.year, d.month))}
    year = trade.year - 1
    ends = {local(p).year:p[1] for p in monthly if local(p).month == 12}
    ends.update({local(p).year:p[1] for p in bars if local(p).month == 12 and local(p).day >= 28})
    cagr = [100*((ends[year]/ends[year-n])**(1/n)-1) if year in ends and year-n in ends else None
            for n in (1,5,10,20)]
    def period_change(cutoff):
        base = next((p[1] for p in reversed(bars) if local(p).date() <= cutoff), None)
        return 100*(intraday[-1][1]/base-1) if base else None
    record = dict(tz=ZONE.key, currency="USD", series=series, prev=previous[1],
                prevDate=local(previous).date().isoformat(), close=last[1], trade=local(last).date().isoformat(),
                sessionDate=trade.isoformat(), cagr=cagr, cagrYear=year, returns=[period_change(trade-timedelta(days=n)) for n in (30,91,183)]
                + [period_change(trade.replace(month=1,day=1)-timedelta(days=1))])
    return add_calendar(record, monthly)


def publish(futures, out):
    baseline = json.loads(gzip.decompress(BASELINE.read_bytes()))
    def refresh(root):
        try:
            record = snapshot(root)
            if record["series"]["1D"][-1][0] >= baseline[root]["series"]["1D"][-1][0]:
                return root, record
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            pass
        record = baseline[root]
        try:
            return root, add_calendar(record, observations(download(root+"=F", "max", "1mo")))
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return root, record
    with ThreadPoolExecutor(max_workers=3) as pool:
        for root, record in pool.map(refresh, FUTURES):
            (out/"charts"/(root+"=F.json")).write_text(json.dumps(record,separators=(",",":")))
            futures[root]["history"] = {k:v for k,v in record.items() if k!="series"}


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as pool:
        records = dict(zip(FUTURES,pool.map(snapshot,FUTURES)))
    BASELINE.write_bytes(gzip.compress(json.dumps(records,separators=(",",":")).encode(),mtime=0))
