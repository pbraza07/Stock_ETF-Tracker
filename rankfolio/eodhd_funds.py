"""Refresh EODHD ETF data in the scheduled job, outside the public site build."""

import csv
import gzip
import json
import math
import os
from bisect import bisect_right
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from dividends import parse_date, record
from trading_ranges import trading_ranges

ROOT = Path(__file__).resolve().parent
SNAPSHOT = ROOT / 'eodhd_funds.json.gz'
ZONE = ZoneInfo('America/New_York')
SOURCE = 'EODHD'


def load():
    return json.loads(gzip.decompress(SNAPSHOT.read_bytes())) if SNAPSHOT.exists() else {}


def decimal(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def as_date(value):
    return parse_date(value, '%Y-%m-%d')


def text(value):
    return value.strip() if isinstance(value, str) and value.strip().lower() not in ('', 'n/a', 'na', 'none', '-') else None


def request(endpoint, ticker, token, **params):
    url = 'https://eodhd.com/api/' + endpoint + '/' + quote(ticker, safe='')
    query = urlencode(dict(api_token=token, fmt='json', **params))
    headers = {'User-Agent': 'RankFolio/1.0', 'Accept': 'application/json'}
    with urlopen(Request(url + '?' + query, headers=headers), timeout=15) as response:
        return json.load(response)


def holdings(data):
    rows = []
    positions = data.get('Holdings') or data.get('Top_10_Holdings') or []
    if isinstance(positions, dict):
        positions = positions.values()
    for entry in positions:
        name = text(entry.get('Name'))
        ticker = text(entry.get('Contract_Code')) or text(entry.get('Code'))
        weight = decimal(entry.get('Assets_%'))
        if weight is not None and (ticker or name):
            rows.append([ticker or '', name or ticker, round(weight, 6)])
    rows.sort(key=lambda row: -row[2])
    count = decimal(data.get('Holdings_Count'))
    return {'holdings': rows, 'count': max(len(rows), int(count or 0))} if rows else {}


def sectors(data):
    weights = [[name, decimal(values.get('Equity_%'))] for name, values in (data.get('Sector_Weights') or {}).items()]
    return [row for row in weights if row[1] is not None and row[1] > 0]


def fundamentals(payload, symbol):
    general, fund = payload.get('General') or {}, payload.get('ETF_Data') or {}
    if general.get('Code') != symbol or general.get('Type') != 'ETF' or not fund:
        return {}
    return dict(name=text(general.get('Name')), category=text(general.get('Category')),
                assets=decimal(fund.get('TotalAssets')), dividendYield=decimal(fund.get('Yield')),
                frequency=text(fund.get('Dividend_Paying_Frequency')), sectors=sectors(fund),
                **holdings(fund))


def filing(payload, symbol):
    info = payload.get('data') or {}
    general = info.get('General') or {}
    if general.get('Code') != symbol or not as_date(general.get('Report_Date')):
        return {}
    result = holdings(info)
    if result:
        result.update(date=general['Report_Date'], holdingsFiling=True, sectors=sectors(info))
    return result


def fund_profile(base, snapshot):
    profile, filed = snapshot.get('fundamentals', {}), snapshot.get('holdings', {})
    result = dict(base)
    for key in ('name', 'category', 'assets', 'sectors'):
        if profile.get(key):
            result[key] = profile[key]
    if not result.get('sectors') and filed.get('sectors'):
        result['sectors'] = filed['sectors']
    # Keep the broader portfolio when the fundamentals feed contains only a top-holdings list.
    for candidate in (filed, profile):
        positions = candidate.get('holdings') or []
        required = len(base.get('holdings') or [])
        if positions and (len(positions) >= required or len(positions) == candidate.get('count')):
            result.update(holdings=positions, count=candidate['count'], date=candidate.get('date'),
                          holdingsSource=SOURCE, holdingsFiling=bool(candidate.get('holdingsFiling')))
            break
    return result


def distributions(payload, today):
    rows = []
    for entry in payload:
        ex = as_date(entry.get('date'))
        cash = decimal(entry.get('unadjustedValue'))
        adjusted = decimal(entry.get('value'))
        if ex and (cash or adjusted or 0) > 0 and (entry.get('currency') or 'USD') == 'USD':
            rows.append((ex, cash if cash and cash > 0 else adjusted, adjusted, as_date(entry.get('paymentDate'))))
    result = record([(day, cash, pay) for day, cash, _, pay in rows], today, SOURCE)
    if result:
        trailing = {(day, amount) for day, cash, adjusted, _ in rows
                    if today - timedelta(days=365) < day <= today
                    for amount in [adjusted if adjusted is not None and adjusted > 0 else cash]}
        result['trailingCash'] = round(sum(cash for _, cash in trailing), 8)
    return result


def timestamp(day, hour):
    return int(datetime.combine(day, time(hour), tzinfo=ZONE).timestamp())


def daily(payload):
    bars = {}
    for entry in payload:
        day = as_date(entry.get('date'))
        close = decimal(entry.get('close'))
        if day and close and close > 0:
            bars[day] = (close, decimal(entry.get('low')), decimal(entry.get('high')), decimal(entry.get('adjusted_close')))
    dates = sorted(bars)
    if len(dates) < 2:
        return {}
    prev, last = dates[-2:]
    adjusted = {day.isoformat(): bars[day][3] for day in dates if bars[day][3] and bars[day][3] > 0}
    points = {day: [timestamp(day, 16), bars[day][0]] for day in dates}
    raw = dict(meta=dict(exchangeTimezoneName=ZONE.key, regularMarketTime=points[last][0],
                         regularMarketPrice=bars[last][0]), timestamp=[points[day][0] for day in dates],
               indicators={'quote': [dict(low=[bars[day][1] for day in dates], high=[bars[day][2] for day in dates])]})

    def window(days, sample=None):
        selected = [day for day in dates if day >= last - timedelta(days=days)]
        if sample:
            selected = list({sample(day): day for day in selected}.values())
        return [points[day] for day in selected]

    series = {'1D': [points[last]], '5D': [points[day] for day in dates[-5:]], '1W': window(6),
              '1M': window(30), '1Y': window(365), '5Y': window(1826, lambda d: d.isocalendar()[:2]),
              '10Y': window(3653, lambda d: (d.year, d.month)), '20Y': window(7306, lambda d: (d.year, d.month))}
    monthly = {day[:7]: value for day, value in adjusted.items()}
    year_ends = {month[:4]: value for month, value in monthly.items() if month.endswith('-12') and month < last.strftime('%Y-%m')}
    if last.month == 12 and last >= date(last.year, 12, 29) and last.year < datetime.now(ZONE).year:
        year_ends[str(last.year)] = monthly.get(last.strftime('%Y-%m'))
    metrics = {}
    latest = adjusted.get(last.isoformat())
    for months in (1, 3, 6):
        index = last.year * 12 + last.month - 1 - months
        year, month = index // 12, index % 12 + 1
        first_next = date(year + (month == 12), month % 12 + 1, 1)
        target = date(year, month, min(last.day, (first_next - timedelta(days=1)).day))
        position = bisect_right(dates, target) - 1
        if position >= 0 and latest:
            at = adjusted.get(dates[position].isoformat())
            if at:
                metrics[str(months)+'M'] = (latest / at - 1) * 100
    previous_year = year_ends.get(str(last.year - 1))
    if latest and previous_year:
        metrics['YTD'] = (latest / previous_year - 1) * 100
    previous_close, close = bars[prev][0], bars[last][0]
    adj_prev = adjusted.get(prev.isoformat())
    change = (latest / adj_prev - 1) * 100 if latest and adj_prev else (close / previous_close - 1) * 100
    return dict(chart=dict(weeklyRanges=trading_ranges(raw, weekly=True), tradingRanges=trading_ranges(raw),
                           prev=previous_close, prevDate=prev.isoformat(), close=close, trade=last.isoformat(),
                           series=series, currency='USD', tz=ZONE.key, source=SOURCE),
                yearEnds=year_ends, adjustedMonths=monthly, returns=metrics, change=change)


def intraday(payload):
    rows = {}
    for bar in payload:
        stamp, price = decimal(bar.get('timestamp')), decimal(bar.get('close'))
        if stamp and stamp > 0 and price and price > 0:
            local = datetime.fromtimestamp(stamp, ZONE)
            if time(9, 30) <= local.time() <= time(16):
                rows[int(stamp)] = price
    dates = sorted({datetime.fromtimestamp(stamp, ZONE).date() for stamp in rows})
    dates = set(dates[-5:])
    return [[stamp, price] for stamp, price in sorted(rows.items()) if datetime.fromtimestamp(stamp, ZONE).date() in dates]


def chart_for(snapshot, fallback=None):
    daily = snapshot.get('daily', {}).get('chart')
    if not daily or fallback and fallback.get('trade', '') > daily['trade']:
        return fallback
    result = {**daily, 'series': dict(daily['series'])}
    bars = snapshot.get('intraday') or []
    zone_date = lambda point: datetime.fromtimestamp(point[0], ZONE).date().isoformat()
    if bars and zone_date(bars[-1]) >= daily['trade']:
        result['series']['1D'] = [point for point in bars if zone_date(point) == zone_date(bars[-1])]
        result['series']['5D'] = bars
    if fallback:
        for period, points in fallback['series'].items():
            primary = result['series'].get(period, [])
            if not primary:
                result['series'][period] = points
            elif period in ('1D', '5D'):
                if points and zone_date(points[-1]) >= zone_date(primary[-1]) and len(points) > len(primary):
                    result['series'][period] = points
            elif period in ('1Y', '5Y', '10Y', '20Y') and points:
                # Use the fallback when the account is entitled to less history for this period.
                if zone_date(primary[0]) > (date.fromisoformat(zone_date(points[0])) + timedelta(days=35)).isoformat():
                    result['series'][period] = points
    return result


def cagr(snapshot, end_year, periods):
    history = snapshot.get('daily', {}).get('yearEnds', {})
    end = history.get(str(end_year))
    return [round(((end / history[str(end_year-years)])**(1/years)-1)*100, 2)
            if end and history.get(str(end_year-years)) else None for years in periods]


def refresh(token, budget):
    if not token:
        print('EODHD ETF refresh skipped. No account token is configured.')
        return
    with (ROOT.parent / 'data/market_snapshot.csv').open() as file:
        symbols = sorted({row['Symbol'] for row in csv.DictReader(file) if row['Type'] == 'ETF'})
    today = datetime.now(ZONE).date()
    since = int((datetime.now(ZONE) - timedelta(days=9)).timestamp())
    configs = {
        'daily': ('eod', 1, 1, {'from': str(today - timedelta(days=21 * 366)), 'period': 'd'}, lambda payload, _: daily(payload)),
        'dividends': ('div', 1, 1, {'from': str(today - timedelta(days=365))}, lambda payload, _: distributions(payload, today)),
        'fundamentals': ('fundamentals', 10, 14, {}, fundamentals),
        'holdings': ('etf/holdings', 10, 28, {}, filing),
        'intraday': ('intraday', 5, 1, {'interval': '5m', 'from': since}, lambda payload, _: intraday(payload)),
    }
    data = load()
    jobs = []
    for symbol in symbols:
        state = data.get(symbol, {})
        for field, (_, _, interval, _, _) in configs.items():
            checked = as_date(state.get('checks', {}).get(field)) or date.min
            if (today - checked).days >= interval:
                jobs.append((checked, symbol, field))
    blocked = set()
    updated = 0
    for _, symbol, field in sorted(jobs):
        endpoint, cost, _, params, transform = configs[field]
        if cost > budget or endpoint in blocked:
            continue
        budget -= cost
        try:
            payload = request(endpoint, symbol + '.US', token, **params)
            result = transform(payload, symbol)
        except HTTPError as error:
            if error.code in (401, 429):
                print(f'EODHD refresh paused (HTTP {error.code}).')
                break
            if error.code in (402, 403):
                blocked.add(endpoint)
            result = None
        except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError):
            result = None
        state = data.setdefault(symbol, {})
        state.setdefault('checks', {})[field] = today.isoformat()
        if result:
            state[field] = result
            updated += 1
    if data:
        content = json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
        SNAPSHOT.write_bytes(gzip.compress(content, mtime=0))
    print(f'EODHD updated {updated} ETF data sections.')


if __name__ == '__main__':
    refresh(os.getenv('EODHD_API_TOKEN'), int(os.getenv('EODHD_DAILY_CALL_BUDGET') or '20'))
