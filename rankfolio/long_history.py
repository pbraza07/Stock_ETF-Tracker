"""Build the 20-year stock price range from actual monthly closing prices."""

import gzip
import json
from datetime import datetime
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

SEED = Path(__file__).with_name('stock_monthly_closes.json.gz')


def load_seed():
    with gzip.open(SEED, mode='rt') as file:
        return json.load(file)


def extend_price_history(record, historical, *, years=20):
    zone = ZoneInfo(record['tz'])
    trade_year, trade_month = (int(value) for value in record['trade'].split('-')[:2])
    start, end = (trade_year - years, trade_month), (trade_year, trade_month)

    def monthly(points):
        closes = {}
        for point in points:
            day = datetime.fromtimestamp(point[0], zone)
            key = day.year, day.month
            if start <= key <= end:
                closes[key] = point
        return closes

    recent = monthly(record['series'].get('10Y') or record['series'].get('1Y', []))
    older = monthly(historical)
    # The provider rescales closing prices after splits. Match the scale of
    # the current price series using completed months common to both datasets.
    overlap = [recent[key][1] / older[key][1] for key in recent.keys() & older.keys() if key < end]
    factor = median(overlap) if overlap else 1
    last_month = max(recent, default=end)
    closes = {key: [stamp, round(price * factor, 6)] if abs(factor - 1) > .01 else [stamp, price]
              for key, (stamp, price) in older.items() if key <= last_month}
    closes.update(recent)
    return [closes[key] for key in sorted(closes)]
