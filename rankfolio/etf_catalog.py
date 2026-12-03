"""Refresh RankFolio's standalone catalog from Yahoo's global ETF screener."""

import gzip
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from time import sleep

CATALOG = Path(__file__).with_name('etf_catalog.json.gz')
SYMBOL = re.compile(r'[A-Z0-9][A-Z0-9.-]{0,29}')
PAGE_SIZE = 250
FIELDS = ('symbol', 'name', 'exchange', 'currency', 'tz', 'price', 'change', 'time',
          'dividendYield', 'assets', 'category', 'family', 'threeMonths', 'ytd')


def load_catalog():
    if not CATALOG.exists():
        return {'fields': FIELDS, 'rows': []}
    with gzip.open(CATALOG, 'rt', encoding='utf-8') as file:
        return json.load(file)


def number(row, key):
    value = row.get(key)
    if isinstance(value, (float, int)) and math.isfinite(value):
        return round(value, 6)


def normalize(row, exchange):
    symbol = str(row.get('symbol') or '').upper()
    if row.get('quoteType') != 'ETF' or row.get('exchange') != exchange or not SYMBOL.fullmatch(symbol):
        return None
    yield_percent = number(row, 'yieldTTM')
    if yield_percent is None:
        yield_percent = number(row, 'dividendYield')
    return (symbol, row.get('longName') or row.get('shortName') or symbol,
            row.get('fullExchangeName') or exchange, row.get('currency') or '',
            row.get('exchangeTimezoneName') or 'UTC', number(row, 'regularMarketPrice'),
            number(row, 'regularMarketChangePercent'), number(row, 'regularMarketTime'),
            yield_percent, number(row, 'netAssets'), row.get('morningstarCategoryName'),
            row.get('fundFamilyName'), number(row, 'trailingThreeMonthNavReturns'),
            number(row, 'ytdReturn'))


def exchange_catalog(exchange):
    import yfinance as yf

    query = yf.ETFQuery('eq', ['exchange', exchange])
    output = {}
    offset = 0
    while True:
        for attempt in range(2):
            try:
                page = yf.screen(query, size=PAGE_SIZE, offset=offset, sortField='ticker', sortAsc=True)
                rows = page['quotes']
                total = int(page['total'])
                if not isinstance(rows, list) or (not rows and offset < total):
                    raise ValueError('Incomplete screener page')
                break
            except Exception as error:
                if attempt:
                    return exchange, list(output.values()), False, type(error).__name__
                sleep(1)
        found = [item for row in rows if (item := normalize(row, exchange))]
        if offset and rows and (not found or not any(item[0] not in output for item in found)):
            return exchange, list(output.values()), False, 'Repeated or invalid screener page'
        output.update((item[0], item) for item in found)
        offset += len(rows)
        if offset >= total:
            return exchange, list(output.values()), len(output) >= total, None


def refresh_catalog():
    import yfinance as yf

    old = load_catalog()
    groups = yf.ETFQuery('eq', ['exchange', 'PCX']).valid_values['exchange']
    exchanges = sorted(set().union(*groups.values()))
    previous = {key: rows for key, rows in old.get('exchanges', {}).items()}
    completed = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for exchange, rows, complete, error in pool.map(exchange_catalog, exchanges):
            if complete:
                previous[exchange] = rows
                completed.append(exchange)
            elif rows:
                by_symbol = {row[0]: row for row in previous.get(exchange, [])}
                by_symbol.update((row[0], row) for row in rows)
                previous[exchange] = [by_symbol[key] for key in sorted(by_symbol)]
            if rows or error:
                print(exchange, len(rows), 'complete' if complete else error or 'partial', flush=True)
    if not any(previous.values()):
        raise RuntimeError('Yahoo did not return ETF listings')
    combined = {row[0]: row for rows in previous.values() for row in rows}
    result = {'fields': FIELDS, 'asOf': datetime.now(timezone.utc).isoformat(),
              'completedExchanges': completed, 'exchangeCount': len(exchanges),
              'exchanges': {key: value for key, value in previous.items() if value}}
    content = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()
    temp = CATALOG.with_suffix('.tmp')
    temp.write_bytes(gzip.compress(content, mtime=0))
    temp.replace(CATALOG)
    print(f'{len(combined):,} Yahoo ETFs across {len(result["exchanges"])} exchanges; {len(completed)}/{len(exchanges)} exchange scans completed')


def public_catalog(currency=None):
    data = load_catalog()
    currency_index = data['fields'].index('currency')
    rows = {row[0]: row for group in data.get('exchanges', {}).values() for row in group
            if currency is None or row[currency_index] == currency}
    return {'fields': data['fields'], 'asOf': data.get('asOf'), 'rows': [rows[key] for key in sorted(rows)]}


if __name__ == '__main__':
    refresh_catalog()
