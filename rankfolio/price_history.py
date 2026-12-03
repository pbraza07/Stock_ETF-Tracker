"""Price and chart snapshots. Publish per-symbol history outside the initial page."""
from trading_ranges import trading_ranges
from long_history import extend_price_history, load_seed
from historical_drawdown import dated_drawdown
import pandas as pd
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


def history(symbol):
    daily=download(symbol,'10y','1d')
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
    intraday=observations(download(symbol,'5d','5m'))
    if intraday and day(intraday[-1][0]) >= trade:
        latest=day(intraday[-1][0])
        series.update({'5D':intraday,'1D':[p for p in intraday if day(p[0])==latest]})
    else:
        # Thinly traded issues may only have dated daily observations.
        series.update({'5D':bars[-5:],'1D':[bars[-1]]})
    return {'weeklyRanges':trading_ranges(daily,weekly=True),'tradingRanges':trading_ranges(daily),'prev':sessions[prev][1],'prevDate':prev.isoformat(),'close':sessions[last][1],
            'trade':last.isoformat(),'currency':meta['currency'],'tz':meta['exchangeTimezoneName'],'series':series}


def seed(symbol):
    shard=hashlib.sha256(symbol.encode()).hexdigest()[0]
    with zipfile.ZipFile(ROOT/'chart_baseline'/(shard+'.zip')) as archive:
        try:
            return json.loads(archive.read(symbol+'.json'))
        except KeyError:
            return None


def publish(stocks, out):
    target=out/'charts'
    target.mkdir(exist_ok=True)
    monthly_closes = load_seed()
    def publish_one(symbol):
        baseline=seed(symbol)
        try:
            if baseline and baseline['trade']==datetime.now(ZoneInfo(baseline['tz'])).date().isoformat():
                record=baseline
            else:
                record=history(symbol)
            if baseline and record['trade']<baseline['trade']:
                record=baseline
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
                raise
            record=baseline
        historical = monthly_closes.get(symbol)
        if historical is None:
            try:
                end = datetime.now(ZoneInfo(record['tz']))
                start = end - timedelta(days=365 * 20 + 40)
                bounds = (int(start.timestamp()), int(end.timestamp()))
                historical = observations(download(symbol, None, '1mo', bounds=bounds))
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                historical = record['series'].get('20Y', [])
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
        return symbol,{k:v for k,v in record.items() if k!='series'}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for symbol,closes in pool.map(publish_one,stocks):
            stocks[symbol]['settled']=closes
            stocks[symbol]['tradingRanges']=closes.get('tradingRanges',{})
            stocks[symbol]['weeklyRanges']=closes.get('weeklyRanges')
