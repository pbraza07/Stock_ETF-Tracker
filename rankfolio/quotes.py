"""Read-only quote service. The static rankings load independently."""
import json
import math
import os
import re
import threading
import time
from datetime import datetime, timedelta
from functools import lru_cache
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.request import Request,urlopen
from zoneinfo import ZoneInfo

from trade_signals import FRAMES, analyze, closed_bars
from fx_market import RANGES, rates

@lru_cache(maxsize=160)
def chart(symbol, interval, period, bucket):
    url=f'https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={period}&interval={interval}'
    with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=6) as response:
        return json.load(response)['chart']['result'][0]

def quote(symbol):
    bucket=int(time.time()//120)
    daily=chart(symbol,'1d','1mo',bucket)
    meta=daily['meta']
    tz=ZoneInfo(meta['exchangeTimezoneName'])
    day=lambda t: datetime.fromtimestamp(t,tz).date().isoformat()
    now=time.time()
    today=day(now)
    session=meta['currentTradingPeriod']['regular']
    rows=[(day(t),p) for t,p in zip(daily['timestamp'],daily['indicators']['quote'][0]['close']) if p is not None]
    trade=day(meta['regularMarketTime'])
    previous=next(((d,p) for d,p in reversed(rows) if d<trade),None)
    closed=trade<today or (day(session['end'])==trade and now>=session['end'])
    close=next((p for d,p in reversed(rows) if d==trade and closed),None)
    session_label='Regular session' if session['start']<=now<session['end'] else 'Outside regular session'
    points=[]
    try:
        intra=chart(symbol,'5m','5d',bucket)
        points=[[t,v] for t,v in zip(intra['timestamp'],intra['indicators']['quote'][0]['close']) if v is not None and day(t)==trade]
    except (KeyError,ValueError,TypeError,OSError):
        pass
    return dict(price=meta['regularMarketPrice'],prev=previous[1] if previous else None,
                prevDate=previous[0] if previous else None,close=close,trade=trade,today=today,
                status=session_label,time=meta['regularMarketTime'],exchange=meta.get('fullExchangeName'),
                currency=meta.get('currency'),points=points,range=[meta.get('regularMarketDayLow'),meta.get('regularMarketDayHigh')],
                annual=[meta.get('fiftyTwoWeekLow'),meta.get('fiftyTwoWeekHigh')],volume=meta.get('regularMarketVolume'))

FUTURES = ('ES', 'YM', 'NQ')


def future_quote(root):
    meta = chart(root + '=F', '5m', '1d', int(time.time() // 120))['meta']
    if meta.get('symbol') != root + '=F' or meta.get('instrumentType') != 'FUTURE':
        raise ValueError('Unexpected instrument')
    return dict(price=meta['regularMarketPrice'], previous=meta.get('previousClose'),
                time=meta['regularMarketTime'], contract=meta.get('shortName'),
                low=meta.get('regularMarketDayLow'), high=meta.get('regularMarketDayHigh'))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path=='/health':
            status,payload=200,{'ok':True}
        elif match:=re.fullmatch(r'/fx/([A-Z]{3})/([A-Z]{3})/(1D|5D|1W|1M|YTD|1Y|5Y|10Y)',self.path):
            try:
                status,payload=200,rates(*match.groups(),chart,int(time.time()//120))
            except (OSError,ValueError,KeyError,TypeError,IndexError,ZeroDivisionError):
                status,payload=503,{'error':'FX history unavailable'}
        elif match:=re.fullmatch(r'/signals/([A-Z0-9][A-Z0-9.-]{0,11})',self.path):
            now=time.time()
            payload={}
            for source,interval,period in [(5,'5m','60d'),(60,'60m','2y'),(1440,'1d','10y')]:
                try:
                    raw=chart(match[1],interval,period,int(now//120))
                    for frame,(width,minutes) in FRAMES.items():
                        if width==source:
                            payload[frame]=analyze(closed_bars(raw,source,minutes,now),minutes,now)
                except (OSError,ValueError,KeyError,TypeError,IndexError):
                    continue
            status=200 if payload else 503
        elif match:=re.fullmatch(r'/futures/(ES|YM|NQ)',self.path):
            try:
                status,payload=200,future_quote(match[1])
            except (OSError,ValueError,KeyError,TypeError,IndexError):
                status,payload=503,{'error':'Futures quote unavailable'}
        elif match:=re.fullmatch(r'/quote/([A-Z0-9][A-Z0-9.-]{0,11})',self.path):
            try:
                payload=quote(match[1])
                status=200
            except Exception:
                status,payload=503,{'error':'Quote provider unavailable'}
        else:
            status,payload=404,{}
        body=json.dumps(payload,allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Access-Control-Allow-Origin','*')
        self.send_header('Cache-Control','public,max-age=90' if status==200 else 'no-store')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

if __name__=='__main__':
    ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','8001'))),Handler).serve_forever()
