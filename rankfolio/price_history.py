"""Price and chart snapshots. Publish per-symbol history outside the initial page."""
from trading_ranges import trading_ranges
from long_history import extend_price_history, load_seed
import zipfile
import hashlib
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
RANGES = ('1D','5D','1W','1M','1Y','5Y','10Y')
# https://investors.airbnb.com/resources/default.aspx
VERIFIED_FIRST_TRADE_DATES = {'ABNB': '2020-12-10'}


def download(symbol, period, interval, *, bounds=None):
    window = f'period1={bounds[0]}&period2={bounds[1]}' if bounds else f'range={period}'
    for host in ('query1','query2'):
        url = f'https://{host}.finance.yahoo.com/v8/finance/chart/{quote(symbol)}?{window}&interval={interval}'
        try:
            with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0'}), timeout=10) as response:
                return json.load(response)['chart']['result'][0]
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            if host == 'query2':
                raise


def observations(result):
    rows=zip(result.get('timestamp',[]),result['indicators']['quote'][0].get('close',[]))
    return sorted({int(t):round(v,4) for t,v in rows if v is not None and v>0 and math.isfinite(v)}.items())


def first_trade_date(meta, tz, trade):
    stamp = meta.get('firstTradeDate')
    if type(stamp) is not int or stamp == 0:
        return None
    try:
        first_trade = datetime.fromtimestamp(stamp, tz).date()
    except (ValueError, OverflowError, OSError):
        return None
    return first_trade.isoformat() if first_trade <= trade else None


def history(symbol, daily=None, *, include_long=False, fetch_intraday=True, sector_history=False):
    daily = daily if daily is not None else download(symbol, '10y', '1d')
    meta=daily['meta']
    tz=ZoneInfo(meta['exchangeTimezoneName'])
    day=lambda t:datetime.fromtimestamp(t,tz).date()
    trade=day(meta['regularMarketTime'])
    sessions={day(t):(t,v) for t,v in observations(daily) if day(t)<=trade}
    regular=meta['currentTradingPeriod']['regular']
    # Providers can advance the advertised session to the next trading day after close.
    finished=trade<day(regular['end']) or (trade==day(regular['end']) and time.time()>=regular['end'])
    if finished and trade not in sessions and meta.get('regularMarketPrice'):
        sessions[trade]=(meta['regularMarketTime'],meta['regularMarketPrice'])
    settled=sorted(d for d in sessions if d<trade or finished)
    if len(settled)<2:
        raise ValueError('Fewer than two completed sessions')
    prev,last=settled[-2:]
    bars=list(sorted(sessions.values()))
    def window(days, sample=None):
        rows=[p for p in bars if day(p[0])>=trade-timedelta(days=days)]
        if sample:
            return list({sample(day(p[0])):p for p in rows}.values())
        return rows
    series={'1W':window(6),'1M':window(30),'1Y':window(365),
            '5Y':window(1826,lambda d:d.isocalendar()[:2]),
            '10Y':window(3653,lambda d:(d.year,d.month))}
    if include_long:
        series['20Y'] = window(7306, lambda d: (d.year, d.month))
    try:
        intraday = observations(download(symbol, '5d', '5m')) if fetch_intraday else []
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        intraday = []
    if intraday and day(intraday[-1][0]) >= trade:
        latest=day(intraday[-1][0])
        series.update({'5D':intraday,'1D':[p for p in intraday if day(p[0])==latest]})
    else:
        # Thinly traded issues may only have dated daily observations.
        series.update({'5D':bars[-5:],'1D':[bars[-1]]})
    result = {'weeklyRanges':trading_ranges(daily,weekly=True),'tradingRanges':trading_ranges(daily),'prev':sessions[prev][1],'prevDate':prev.isoformat(),'close':sessions[last][1],
            'trade':last.isoformat(),'currency':meta['currency'],'tz':meta['exchangeTimezoneName'],'series':series,
            'firstTradeDate':first_trade_date(meta,tz,trade)}
    if sector_history:
        result['sectorDaily'] = [[day(t).isoformat(), value] for t, value in window(400) if day(t) <= last]
    return result


def seed(symbol, folder='chart_baseline'):
    shard=hashlib.sha256(symbol.encode()).hexdigest()[0]
    path = ROOT / folder / (shard + '.zip')
    if not path.exists():
        return None
    with zipfile.ZipFile(path) as archive:
        try:
            return json.loads(archive.read(symbol+'.json'))
        except KeyError:
            return None


def publish(stocks, out, *, sector_symbols=()):
    from historical_drawdown import dated_drawdown
    import pandas as pd
    target=out/'charts'
    target.mkdir(exist_ok=True)
    monthly_closes = load_seed()
    def publish_one(symbol):
        fund = stocks[symbol].get('kind') == 'ETF'
        baseline = seed(symbol, 'fund_chart_baseline') if fund else seed(symbol)
        try:
            if baseline and baseline['trade']==datetime.now(ZoneInfo(baseline['tz'])).date().isoformat():
                record=baseline
            else:
                record=history(symbol, fetch_intraday=not fund, sector_history=symbol in sector_symbols)
            if baseline and record['trade']<baseline['trade']:
                record={**baseline, 'firstTradeDate':record.get('firstTradeDate') or baseline.get('firstTradeDate')}
        except (OSError,ValueError,KeyError,IndexError,TypeError):
            # Prefer the last deployed observation if a provider refresh fails.
            try:
                url='https://rankfolio.onrender.com/charts/'+quote(symbol)+'.json'
                with urlopen(url,timeout=5) as response:
                    cached=json.load(response)
                if all(cached['series'].get(k) for k in RANGES) and (not baseline or cached['trade']>=baseline['trade']):
                    baseline=cached
            except (OSError,ValueError,KeyError,TypeError):
                pass
            if not baseline:
                if not fund:
                    raise
                return symbol, {'currency': 'USD', 'tz': 'America/New_York', 'trade': '', 'series': {}}, None
            record=baseline
        if symbol in VERIFIED_FIRST_TRADE_DATES:
            record['firstTradeDate'] = VERIFIED_FIRST_TRADE_DATES[symbol]
        historical = monthly_closes.get(symbol) or (baseline or {}).get('series', {}).get('20Y')
        if historical is None:
            try:
                end = datetime.now(ZoneInfo(record['tz']))
                start = end - timedelta(days=365 * 20 + 40)
                bounds = (int(start.timestamp()), int(end.timestamp()))
                historical = observations(download(symbol, None, '1mo', bounds=bounds))
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                historical = record['series'].get('20Y', [])
        sector = None
        if symbol in sector_symbols:
            zone = ZoneInfo(record['tz'])
            def local_date(stamp):
                return datetime.fromtimestamp(stamp, zone).date().isoformat()
            daily = record.pop('sectorDaily', None)
            if daily is None:
                daily = [[local_date(t), value] for t, value in record['series'].get('1Y', [])
                         if local_date(t) <= record['trade']]
            monthly = [[local_date(t)[:7], value] for t, value in extend_price_history(record, historical, years=21)]
            sector = {'daily': daily, 'monthly': monthly}
        long_range = extend_price_history(record, historical)
        daily_points = record['series'].get('1Y', [])
        record.pop('longRangeDaily', None)
        record['series']['20Y'] = long_range
        if len(long_range) < 2 and len(daily_points) > len(long_range):
            record['series']['20Y'] = daily_points
            record['longRangeDaily'] = True
        if 'drawdown' not in stocks[symbol]:
            zone = ZoneInfo(record['tz'])
            recent_points = record['series'].get('1Y') or record['series']['20Y']
            closes = pd.Series({datetime.fromtimestamp(t, zone).date().isoformat(): v
                                for t, v in recent_points}, dtype=float).sort_index()
            if len(closes) > 1:
                value, trough = dated_drawdown(closes.pct_change().dropna())
                stocks[symbol]['drawdown'] = dict(value=round(value, 4), trough=trough)
        (target/(symbol+'.json')).write_text(json.dumps(record,separators=(',',':'),allow_nan=False))
        return symbol,{k:v for k,v in record.items() if k!='series'},sector
    sector_prices = {}
    with ThreadPoolExecutor(max_workers=10) as pool:
        for symbol,closes,sector in pool.map(publish_one,stocks):
            stocks[symbol]['settled']=closes
            stocks[symbol]['tradingRanges']=closes.get('tradingRanges',{})
            stocks[symbol]['weeklyRanges']=closes.get('weeklyRanges')
            if sector is not None:
                sector_prices[symbol] = sector
    return sector_prices

