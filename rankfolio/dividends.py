"""Collect cash distributions for the exact security on each stock card."""
import csv
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from html import unescape
from pathlib import Path
from statistics import median
from functools import partial
from urllib.parse import quote
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
SEED = ROOT / 'dividends.json'
# CCZ is a debt security with exchangeable notes, so it has no equity dividend.
NO_EQUITY = {'CCZ'}
# The depositary program is new and has too few US payouts to infer its schedule.
FREQUENCY_FALLBACK = {'SKHY': 'Quarterly'}
FREQUENCIES = {'Monthly': 12, 'Quarterly': 4, 'Semiannual': 2, 'Annual': 1}


def fetch(url):
    headers = [] if url.startswith('https://stockanalysis.com/') else ['-A', 'Mozilla/5.0']
    response = subprocess.run(['curl', '-fsSL', '--max-time', '8', '--max-filesize', '2000000',
                               *headers, url], capture_output=True)
    if response.returncode:
        raise OSError(f'Dividend provider request failed ({response.returncode})')
    return response.stdout.decode(errors='replace')


def parse_date(value, pattern):
    try:
        return datetime.strptime(value.strip(), pattern).date()
    except (AttributeError, ValueError):
        return None


def amount(value):
    if not re.fullmatch(r'\$?[\d,]+(?:\.\d+)?', value.strip()):
        return None
    number = float(value.strip().lstrip('$').replace(',', ''))
    return number if number > 0 else None


def record(rows, checked, provider, frequency=None):
    if not rows:
        return {}
    rows = sorted(set(rows), key=lambda r: (r[0], r[1], r[2] or date.min))
    past = [row for row in rows if row[0] <= checked]
    day, cash, pay = next((row for row in rows if row[0] >= checked), rows[-1])
    dates = sorted({day for day, _, _ in past})[-6:]
    if not frequency:
        intervals = [(end - start).days for start, end in zip(dates, dates[1:])]
        gap = median(intervals) if len(intervals) >= 2 else 0
        frequency = next((name for start, end, name in (
            (25, 35, 'Monthly'), (70, 110, 'Quarterly'),
            (145, 215, 'Semiannual'), (325, 400, 'Annual')
        ) if start <= gap <= end), None)
    recent = (checked - day).days <= 400
    trailing_cash = sum(value for day, value, _ in past if day > checked - timedelta(days=365))
    return dict(status='reported', trailingCash=round(trailing_cash, 8), trailingAsOf=checked.isoformat(), amount=cash, exDate=day.isoformat(), payDate=pay.isoformat() if pay else None,
                frequency=frequency, payments=FREQUENCIES.get(frequency) if recent else None,
                historical=not recent, provider=provider)


def stockanalysis(symbol, checked, fund=False):
    section = 'etf' if fund else 'stocks'
    url = f'https://stockanalysis.com/{section}/' + quote(symbol.lower().replace('-', '.'), safe='.') + '/dividend/'
    page = fetch(url)
    if not re.search(r'<title>[^<]*\b' + re.escape(symbol.replace('-', '.')) + r'\b[^<]*Dividend', page, re.I):
        return {}
    if 'There is no dividend history available for' in page and 'history:[]' in page:
        return {'status': 'none', 'provider': 'Stock Analysis'}
    freq = re.search(r'\bexdiv:"[^"]*",frequency:"([^"]+)"', page)
    frequency = {'Semi-Annual': 'Semiannual', 'Semi-Annually': 'Semiannual', 'Annually': 'Annual',
                 'Other': 'Irregular', 'Special': 'Special'}.get(freq[1], freq[1]) if freq and freq[1] != 'n/a' else None
    rows = []
    for ex, cash, pay in re.findall(r'\{dt:"([^"]+)",amt:"([^"]+)",dec:"[^"]*",record:"[^"]*",pay:"([^"]*)"', page):
        day = parse_date(ex, '%Y-%m-%d')
        value = amount(unescape(cash))
        if day and value:
            rows.append((day, value, parse_date(pay, '%Y-%m-%d')))
    return record(rows, checked, 'Stock Analysis', frequency or FREQUENCY_FALLBACK.get(symbol))


def nasdaq(symbol, checked, fund=False):
    ticker = quote(symbol.replace('-', '.'), safe='.')
    asset = 'etf' if fund else 'stocks'
    url = f'https://api.nasdaq.com/api/quote/{ticker}/dividends?assetclass={asset}'
    data = json.loads(fetch(url)).get('data') or {}
    rows = []
    for row in ((data.get('dividends') or {}).get('rows') or []):
        currency = row.get('currency')
        cash = row.get('amount') or ''
        if currency != 'USD' and (currency or not cash.startswith('$')):
            continue
        day = parse_date(row.get('exOrEffDate'), '%m/%d/%Y')
        value = amount(cash)
        if day and value:
            rows.append((day, value, parse_date(row.get('paymentDate'), '%m/%d/%Y')))
    return record(rows, checked, 'Nasdaq')


def chart_distributions(symbol, checked):
    ticker = quote(symbol, safe='')
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=5y&interval=1mo&events=div'
    results = json.loads(fetch(url))['chart'].get('result') or []
    if not results:
        return {}
    chart = results[0]
    meta = chart['meta']
    if meta.get('symbol') != symbol or meta.get('currency') != 'USD':
        return {}
    zone = ZoneInfo(meta['exchangeTimezoneName'])
    rows = []
    for event in chart.get('events', {}).get('dividends', {}).values():
        cash = event.get('amount')
        if isinstance(cash, (int, float)) and 0 < cash < float('inf'):
            rows.append((datetime.fromtimestamp(event['date'], zone).date(), cash, None))
    if not rows and chart.get('timestamp') and not chart.get('events', {}).get('dividends'):
        return {'status': 'none', 'provider': 'Historical distributions'}
    return record(rows, checked, 'Historical distributions', FREQUENCY_FALLBACK.get(symbol))


def merge_records(current, candidate, checked):
    merged = merge_payout(current, candidate, checked)
    if merged.get('status') == 'reported':
        history = max((current, candidate), key=lambda r: r.get('trailingAsOf', ''))
        if 'trailingCash' in history:
            merged = {**merged, 'trailingCash': history['trailingCash'], 'trailingAsOf': history['trailingAsOf']}
    return merged


def merge_payout(current, candidate, checked):
    if candidate.get('status') != 'reported':
        if candidate.get('status') == 'none' and current.get('status') != 'reported':
            return candidate
        return current or candidate
    if current.get('status') != 'reported':
        return candidate
    old_date, new_date = current['exDate'], candidate['exDate']
    if new_date == old_date:
        if current.get('payDate') and not candidate.get('payDate'):
            current, candidate = candidate, current
        merged = {**candidate, **{k: current[k] for k in ('payDate', 'frequency')
                                 if candidate.get(k) is None and current.get(k) is not None}}
        merged['payments'] = None if merged['historical'] else FREQUENCIES.get(merged['frequency'])
        return merged
    # Keep the nearest announced distribution or the most recent historical one.
    def priority(day):
        is_upcoming = day >= checked.isoformat()
        ordinal = date.fromisoformat(day).toordinal()
        return is_upcoming, -ordinal if is_upcoming else ordinal
    return candidate if priority(new_date) > priority(old_date) else current


def lookup(symbol, checked, fund=False):
    if symbol in NO_EQUITY:
        return {'status': 'none', 'provider': 'Security type'}
    result = {}
    supplementary = (partial(stockanalysis, fund=fund), partial(nasdaq, fund=fund))
    providers = (chart_distributions, *supplementary) if fund else (*supplementary, chart_distributions)
    for provider in providers:
        if provider is chart_distributions and result.get('status') == 'none':
            break
        try:
            result = merge_records(result, provider(symbol, checked), checked)
        except (OSError, ValueError, TypeError, KeyError):
            continue
        if result.get('frequency') and result.get('payDate'):
            break
    return result


def dividend_data(symbols, refresh=False, funds=()):
    previous = json.loads(SEED.read_text()) if SEED.exists() else {}
    funds = set(funds)
    symbols = sorted(set(symbols) | funds)
    today = datetime.now(ZoneInfo('America/New_York')).date()
    pending = [s for s in symbols if refresh or previous.get(s, {}).get('status') in (None, 'unavailable') or
               (previous[s].get('status') == 'reported' and 'trailingCash' not in previous[s])]
    with ThreadPoolExecutor(max_workers=8) as pool:
        for symbol, result in zip(pending, pool.map(lambda s: lookup(s, today, s in funds), pending)):
            merged = merge_records(previous.get(symbol, {}), result, today)
            if merged:
                previous[symbol] = merged
    return {s: previous.get(s, {'status': 'unavailable'}) for s in symbols}


if __name__ == '__main__':
    with (ROOT.parent / 'data/market_snapshot.csv').open() as file:
        universe = list(csv.DictReader(file))
    records = dividend_data((row['Symbol'] for row in universe if row['Type'] == 'Stock'), refresh=True,
                            funds=(row['Symbol'] for row in universe if row['Type'] == 'ETF'))
    SEED.write_text(json.dumps(records, sort_keys=True, indent=1) + '\n')
    for status in ('reported', 'none', 'unavailable'):
        matched = [s for s, record in records.items() if record['status'] == status]
        print(f'{status}: {len(matched)}' + (f' ({", ".join(matched)})' if status == 'unavailable' else ''))
