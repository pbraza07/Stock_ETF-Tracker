"""Yahoo chart and fund fields for ETFs outside the original static snapshot."""

from bisect import bisect_right
from calendar import monthrange
from datetime import date, datetime
import math
from zoneinfo import ZoneInfo

from dividends import record
from price_history import history, observations as price_observations
from long_history import extend_price_history


def adjusted_closes(raw):
    zone = ZoneInfo(raw['meta']['exchangeTimezoneName'])
    stamps = raw.get('timestamp', [])
    values = (raw['indicators'].get('adjclose') or [{}])[0].get('adjclose', [])
    return sorted({datetime.fromtimestamp(stamp, zone).date(): value
                   for stamp, value in zip(stamps, values)
                   if isinstance(value, (int, float)) and math.isfinite(value) and value > 0}.items())


def performance(raw, today, monthly=None):
    observations = adjusted_closes(raw)
    if not observations:
        return {}
    days, values = zip(*observations)
    y, m = days[-1].year, days[-1].month
    end_year = today.year - 1
    long_observations = adjusted_closes(monthly) if monthly else []
    year_ends = {d.year: value for d, value in long_observations if d.month == 12 and d.year <= end_year}
    year_ends.update({d.year: value for d, value in observations if d.month == 12 and d.day >= 24 and d.year <= end_year})
    cagr_end = year_ends.get(end_year)

    def trailing(months):
        year, month = divmod(y * 12 + m - 1 - months, 12)
        month += 1
        comparison = date(year, month, min(days[-1].day, monthrange(year, month)[1]))
        index = bisect_right(days, comparison) - 1
        return round((values[-1] / values[index] - 1) * 100, 4) if index >= 0 else None

    prev_year_end = year_ends.get(y - 1)
    yearly = [(cagr_end / year_ends[end_year - years])**(1 / years) - 1
              if cagr_end and year_ends.get(end_year - years) else None for years in (1, 5, 10, 20)]
    peak, trough, drawdown = values[0], None, 0
    drawdown_observations = [point for point in long_observations if (point[0].year, point[0].month) < (days[0].year, days[0].month)] + observations
    peak = drawdown_observations[0][1]
    for day, value in drawdown_observations:
        peak = max(peak, value)
        change = value / peak - 1
        if change < drawdown:
            trough, drawdown = day.isoformat(), change
    individual = {year: round(100 * (year_ends[year] / year_ends[year-1] - 1), 4)
                  for year in range(end_year-19, end_year+1) if year in year_ends and year-1 in year_ends}
    return dict(annualReturns=individual, cagrYear=end_year, cagr=[round(x * 100, 4) if x is not None else None for x in yearly],
                returns=[trailing(1), trailing(3), trailing(6),
                         round((values[-1] / prev_year_end - 1) * 100, 4) if prev_year_end else None],
                drawdown={'value': round(drawdown * 100, 4), 'trough': trough} if len(days) > 1 else None)


def distribution_data(raw, today):
    zone = ZoneInfo(raw['meta']['exchangeTimezoneName'])
    rows = []
    for event in raw.get('events', {}).get('dividends', {}).values():
        amount, stamp = event.get('amount'), event.get('date')
        if isinstance(amount, (int, float)) and 0 < amount < float('inf') and isinstance(stamp, (int, float)):
            payment = event.get('paymentDate')
            paid = datetime.fromtimestamp(payment, zone).date() if isinstance(payment, (int, float)) and payment > 0 else None
            rows.append((datetime.fromtimestamp(stamp, zone).date(), amount, paid))
    return record(rows, today, 'Yahoo Finance') if rows else {'status': 'none', 'provider': 'Yahoo Finance'}


def fund_history(symbol, raw, monthly=None):
    meta = raw['meta']
    if meta.get('symbol') != symbol or meta.get('instrumentType') != 'ETF':
        raise ValueError('Unexpected fund')
    zone = ZoneInfo(meta['exchangeTimezoneName'])
    today = datetime.now(zone).date()
    chart = history(symbol, daily=raw, include_long=True, fetch_intraday=False)
    if monthly and monthly.get('meta', {}).get('symbol') == symbol:
        chart['series']['20Y'] = extend_price_history(chart, price_observations(monthly))
    if len(chart['series']['20Y']) < 2 and len(chart['series']['1Y']) > 1:
        chart['series']['20Y'] = chart['series']['1Y']
        chart['longRangeDaily'] = True
    dividend = distribution_data(raw, today)
    fund = performance(raw, today, monthly)
    settled = {key: value for key, value in chart.items() if key != 'series'}
    return dict(fund={**fund, 'dividend': dividend, 'settled': settled,
                      'weeklyRanges': chart['weeklyRanges'], 'tradingRanges': chart['tradingRanges']},
                chart=chart)
