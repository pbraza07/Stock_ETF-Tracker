"""Read-only quote service. The static rankings load independently."""
import json
import schwab_connection
import broker_settings
from uuid import uuid4
import math
import os
import re
import threading
import time
from datetime import datetime, timedelta
from functools import lru_cache
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.parse import quote as encode_symbol, unquote, urlencode
from zoneinfo import ZoneInfo

from technical_score import long_scorecard, monthly_history, scorecard
from trade_signals import FRAMES, analyze, closed_bars
import push_registry as push
from trading_ranges import trading_ranges
from fx_market import RANGES, rates
from etf_details import fund_history
from dividends import stockanalysis as supplementary_dividends
from funds import yahoo_lookup, lookup as fallback_holdings
from etf_catalog import SYMBOL

@lru_cache(maxsize=160)
def chart(symbol, interval, period, bucket, events=None):
    args = {'range': period, 'interval': interval}
    if events:
        args['events'] = events
    url = 'https://query1.finance.yahoo.com/v8/finance/chart/' + encode_symbol(symbol, safe='') + '?' + urlencode(args)
    with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=8) as response:
        return json.load(response)['chart']['result'][0]


@lru_cache(maxsize=96)
def etf_history(symbol, bucket):
    raw = chart(symbol, '1d', '10y', bucket, 'div,splits')
    try:
        monthly = chart(symbol, '1mo', 'max', bucket)
    except (OSError, KeyError, IndexError, ValueError, TypeError):
        monthly = None
    result = fund_history(symbol, raw, monthly)
    distribution = result['fund']['dividend']
    meta = raw['meta']
    us_listed = meta.get('exchangeName') in {'PCX', 'BTS', 'ASE', 'NYQ', 'NGM', 'NMS', 'NCM', 'NAS'}
    if us_listed and distribution.get('exDate') and not distribution.get('payDate'):
        checked = datetime.now(ZoneInfo(meta['exchangeTimezoneName'])).date()
        try:
            supplemental = supplementary_dividends(symbol, checked, fund=True)
            if supplemental.get('exDate') == distribution['exDate'] and supplemental.get('payDate'):
                distribution['payDate'] = supplemental['payDate']
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return result


@lru_cache(maxsize=192)
def etf_holdings(symbol, bucket):
    try:
        yahoo = yahoo_lookup(symbol, 'holdings')
    except (OSError, ValueError, TypeError):
        yahoo = {}
    if not yahoo.get('category'):
        try:
            yahoo.update(yahoo_lookup(symbol, 'profile'))
        except (OSError, ValueError, TypeError):
            pass
    result = {'yahoo': yahoo}
    if not yahoo.get('holdings') and '.' not in symbol:
        try:
            result.update(fallback_holdings(symbol))
        except (OSError, ValueError, TypeError):
            pass
    return result

def quote(symbol):
    bucket=int(time.time()//120)
    daily=chart(symbol,'1d','3mo',bucket)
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
    return dict(tradingRanges=trading_ranges(daily),weeklyRanges=trading_ranges(daily,weekly=True,now=now),price=meta['regularMarketPrice'],prev=previous[1] if previous else None,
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


CANDLE_FRAMES = {
    '5M': ('5m', '5d'), '15M': ('15m', '5d'), '30M': ('30m', '1mo'),
    '1H': ('60m', '1mo'), '4H': ('60m', '3mo'), '1D': ('1d', '1y'),
    '1W': ('1wk', '5y'), '1M': ('1mo', 'max'),
}


def candle_history(symbol, frame, bucket):
    interval, period = CANDLE_FRAMES[frame]
    raw = chart(symbol, interval, period, bucket)
    meta = raw['meta']
    quote = raw['indicators']['quote'][0]
    candles = []
    for stamp, opening, high, low, close in zip(raw['timestamp'], quote['open'],
                                               quote['high'], quote['low'], quote['close']):
        prices = (opening, high, low, close)
        if all(isinstance(v, (int, float)) and math.isfinite(v) for v in prices) and low <= min(opening, close) <= max(opening, close) <= high:
            candles.append([stamp, opening, high, low, close])
    if frame == '4H':
        groups = {}
        zone = ZoneInfo(meta.get('exchangeTimezoneName') or 'UTC')
        session = (meta.get('currentTradingPeriod') or {}).get('regular') or {}
        security = meta.get('instrumentType') in ('EQUITY','ETF')
        anchor = datetime.fromtimestamp(session.get('start', 0), zone).time()
        for stamp, opening, high, low, close in candles:
            date = datetime.fromtimestamp(stamp, zone).date()
            origin = int(datetime.combine(date, anchor, zone).timestamp()) if security else 0
            key = origin + (stamp-origin)//14400*14400
            if key in groups:
                candle = groups[key]
                candle[2] = max(candle[2], high)
                candle[3] = min(candle[3], low)
                candle[4] = close
            else:
                groups[key] = [stamp, opening, high, low, close]
        candles = list(groups.values())
    return {'currency': meta.get('currency'), 'zone': meta.get('exchangeTimezoneName'), 'candles': candles[-120:]}


class Handler(BaseHTTPRequestHandler):
    def send_json(self,status,payload):
        body=json.dumps(payload,allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Access-Control-Allow-Origin','*')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        if self.path in ('/api/schwab/card-quotes','/api/schwab/card-cache','/api/schwab/fundamentals','/api/schwab/fundamental-grades','/api/schwab/option-research','/api/schwab/stream-live','/api/schwab/history-research','/api/schwab/v3-scorecard','/api/schwab/saved-settings','/api/schwab/connection-alerts','/api/data-refresh/request'):
            from schwab_card_quotes import ORIGIN, reply
            return reply(self,204 if self.headers.get('Origin')==ORIGIN else 403)
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin','https://rankfolio.onrender.com')
        self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS')
        self.send_header('Access-Control-Allow-Headers','Content-Type')
        self.end_headers()

    def do_POST(self):
        if self.path == '/api/data-refresh/request':
            from historical_refresh import request
            return request(self)
        if self.path == '/api/schwab/connection-alerts':
            from connection_manager import bind_request
            return bind_request(self)
        if self.path == '/api/schwab/saved-settings':
            from saved_settings import request
            return request(self)
        if self.path == '/api/schwab/v3-scorecard':
            from v3_scorecard import request
            return request(self)
        if self.path == '/api/schwab/stream-live':
            from schwab_stream_live import request
            return request(self)
        if self.path == '/api/schwab/history-research':
            from schwab_history_research import request
            return request(self)
        if self.path == '/api/schwab/fundamental-grades':
            from fundamental_intelligence import request
            return request(self)
        if self.path == '/api/schwab/fundamentals':
            from schwab_fundamentals import request
            return request(self)
        if self.path == '/api/schwab/option-research':
            from schwab_option_research import request_options
            return request_options(self)
        if self.path in ('/api/schwab/card-quotes','/api/schwab/card-cache'):
            from schwab_card_quotes import snapshot
            return snapshot(self,cache_only=self.path.endswith('/card-cache'))
        if self.path == '/api/schwab/progressive-settings':
            from progressive_bridge_settings import dashboard
            return dashboard(self)
        if self.path == broker_settings.PATH:
            return broker_settings.dashboard(self)
        if self.path=='/api/schwab/callback':
            return schwab_connection.callback(self)
        if self.path=='/api/scanner/progressive-preview':
            from scanner_progressive_bridge import request
            return request(self)
        if self.path=='/api/scanner/published':
            return self.receive_published_signals()
        try:
            length=int(self.headers.get('Content-Length',0))
            if length<1 or length>(2000000 if self.path=='/push/checkpoint' else 6000):
                return self.send_json(413,{})
            if self.path=='/push/checkpoint':
                push.crypto('worker',{'token':self.headers.get('Authorization','').removeprefix('Bearer ')})
                request=json.loads(self.rfile.read(length))
                if 'checkpoint' in request:
                    return self.send_json(200,push.checkpoint(request['checkpoint'],request['events'],request.get('scan')))
                return self.send_json(200,push.checkpoint(request))
            if self.path not in ('/push/register','/push/remove','/push/test') or self.headers.get('Origin')!='https://rankfolio.onrender.com':
                return self.send_json(403,{})
            sub=json.loads(self.rfile.read(length))
            ident=push.subscribe(sub,self.path!='/push/remove')
            if self.path=='/push/test':
                status=push.deliver(ident,sub,{'id':'test/'+uuid4().hex,
                    'title':'RankFolio test','body':'This device can receive stock signal notifications.'})
                if status in (404,410):
                    return self.send_json(410,{'error':'Device subscription expired'})
                return self.send_json(200 if status<300 else 502,{'accepted':status<300})
            self.send_json(200,{'ok':True})
        except (ValueError,KeyError,TypeError):
            self.send_json(400,{'error':'Invalid device registration'})
        except Exception:
            self.send_json(503,{'error':'Push service unavailable'})

    def receive_published_signals(self):
        from routing_inbox import stage_ledger

        authorization = self.headers.get('Authorization','')
        if not authorization.startswith('Bearer '):
            return self.send_json(401,{'error':'Scanner authorization required'})
        try:
            push.crypto('worker',{'token':authorization.removeprefix('Bearer ')})
        except Exception:
            return self.send_json(403,{'error':'Scanner authorization rejected'})
        try:
            length = int(self.headers.get('Content-Length','0'))
            if not 0<length<=1_000_000:
                return self.send_json(413,{'error':'Invalid scanner payload size'})
            ledger = json.loads(self.rfile.read(length))
            if not isinstance(ledger,dict):
                return self.send_json(400,{'error':'Invalid scanner payload'})
            count = stage_ledger(ledger)
        except (ValueError,KeyError,TypeError,AttributeError):
            return self.send_json(400,{'error':'Invalid scanner payload'})
        except Exception:
            return self.send_json(503,{'error':'Routing inbox unavailable'})
        if count:
            print(f'Publication staged {count} new routing signals',flush=True)
        return self.send_json(200,{'staged':count})

    def do_GET(self):
        if self.path == '/api/data-refresh/status':
            from historical_refresh import status
            try:return self.send_json(200,status())
            except Exception:return self.send_json(503,{'error':'Historical refresh status unavailable'})
        if self.path in ('/api/schwab/card-connect','/api/schwab/card-auto-connect'):
            from schwab_card_quotes import connect
            return connect(self,automatic=self.path.endswith('/card-auto-connect'))
        if self.path.partition('?')[0] == '/api/schwab/progressive-settings':
            from progressive_bridge_settings import dashboard
            return dashboard(self)
        if self.path == broker_settings.PATH:
            return broker_settings.dashboard(self)
        if self.path.startswith('/api/schwab/live-data/statement?') or self.path in ('/api/schwab/live-data','/api/schwab/live-data/snapshot','/api/schwab/live-data/script.js'):
            from schwab_live_view import handle
            return handle(self)
        if self.path=='/api/schwab/connect':
            return schwab_connection.connect(self)
        if self.path=='/push/status':
            try:return self.send_json(200,push.status())
            except Exception:return self.send_json(503,{'error':'Push status unavailable'})
        if self.path=='/push/config':
            try:return self.send_json(200,push.crypto('config',{}))
            except Exception:return self.send_json(503,{'error':'Push configuration unavailable'})
        if self.path=='/health':
            status,payload=200,{'ok':True}
        elif match:=re.fullmatch(r'/candles/(5M|15M|30M|1H|4H|1D|1W|1M)/([A-Z0-9][A-Z0-9.%=\\-]{0,35})',self.path):
            frame, symbol = match.groups()
            symbol = unquote(symbol)
            if not re.fullmatch(r'[A-Z0-9][A-Z0-9.\\-]{0,29}(?:=[FX])?', symbol):
                status,payload=400,{'error':'Invalid chart symbol'}
            else:
                try:
                    status,payload=200,candle_history(symbol,frame,int(time.time()//90))
                except (OSError,ValueError,KeyError,TypeError,IndexError):
                    status,payload=503,{'error':'Candle history unavailable'}
        elif match:=re.fullmatch(r'/fx/([A-Z]{3})/([A-Z]{3})/(1D|5D|1W|1M|YTD|1Y|5Y|10Y|20Y)',self.path):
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
                            payload[frame]['scorecard']=scorecard(raw,source,minutes,now)
                    if source==1440:
                        payload['1W']={'scorecard':long_scorecard(raw,'1W',now)}
                except (OSError,ValueError,KeyError,TypeError,IndexError):
                    continue
            if payload:
                try:
                    monthly=monthly_history(match[1],int(now//86400))
                    payload['1Mo']={'scorecard':long_scorecard(monthly,'1Mo',now)}
                except (OSError,ValueError,KeyError,TypeError,IndexError):
                    pass
            status=200 if payload else 503
        elif match:=re.fullmatch(r'/futures/(ES|YM|NQ)',self.path):
            try:
                status,payload=200,future_quote(match[1])
            except (OSError,ValueError,KeyError,TypeError,IndexError):
                status,payload=503,{'error':'Futures quote unavailable'}
        elif match:=re.fullmatch(r'/etf/([^/]+)/(history|holdings)', self.path):
            symbol, kind = match.groups()
            if not SYMBOL.fullmatch(symbol):
                return self.send_json(404, {})
            try:
                if kind == 'history':
                    payload = etf_history(symbol, int(time.time() // 3600))
                else:
                    payload = etf_holdings(symbol, int(time.time() // 86400))
                status = 200
            except (OSError, ValueError, KeyError, TypeError, IndexError):
                status, payload = 503, {'error': 'ETF data unavailable'}
        elif match:=re.fullmatch(r'/quote/([A-Z0-9][A-Z0-9.-]{0,29})',self.path):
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

def initialize_execution_store():
    """Install the isolated trade tables without interrupting quote availability."""
    import subprocess
    from pathlib import Path

    database_url = os.environ.get('DATABASE_URL')
    if not database_url:
        print('Schwab execution storage: database configuration missing', flush=True)
        return
    migration = Path(__file__).with_name('migrations') / '001_execution.sql'
    try:
        subprocess.run(
            ['psql', '--dbname', database_url, '-X', '--set', 'ON_ERROR_STOP=1', '--file', str(migration)],
            env={**os.environ, 'PGDATABASE': database_url, 'PGCONNECT_TIMEOUT': '8'},
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30, check=True,
        )
    except FileNotFoundError:
        print('Schwab execution storage: psql unavailable', flush=True)
    except subprocess.TimeoutExpired:
        print('Schwab execution storage: database timeout', flush=True)
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode(errors='replace').lower()
        categories = ('permission denied', 'password authentication failed',
                      'could not translate host name', 'connection refused',
                      'does not exist', 'invalid uri', 'timeout expired')
        reason = next((item for item in categories if item in detail), 'database error')
        print('Schwab execution storage: ' + reason, flush=True)
    else:
        print('Schwab execution storage: tables ready', flush=True)


def run_routing_restart_simulation():
    from routing_restart_simulation import run

    try:
        run()
    except Exception as error:
        print(f'Routing restart simulation failed: {type(error).__name__}', flush=True)


def stage_scanner_signals():
    from routing_inbox import stage

    while True:
        try:
            stage()
        except Exception as error:
            print(f'Routing inbox staging failed: {type(error).__name__}', flush=True)
        time.sleep(60)


if __name__=='__main__':
    initialize_execution_store()
    threading.Thread(target=push.run_modeled_open_alerts, daemon=True).start()
    if os.environ.get('DATABASE_URL'):
        from schwab_fundamentals import run as fundamentals_run
        threading.Thread(target=fundamentals_run,daemon=True).start()
        from schwab_quote_cache import run as cache_run
        threading.Thread(target=cache_run,daemon=True).start()
        from classic_paper import run as classic_run
        threading.Thread(target=classic_run,args=(chart,),daemon=True).start()
        from adaptive_paper import run as adaptive_run
        threading.Thread(target=adaptive_run,args=(chart,),daemon=True).start()
        from independent_paper import run as run_independent
        threading.Thread(target=run_independent,daemon=True).start()
        from order_worker import run
        from connection_manager import run as connection_run
        threading.Thread(target=connection_run,daemon=True).start()
        from v4_schwab import run as run_v4
        threading.Thread(target=run_v4,args=(chart,),daemon=True).start()
        from v3_forward import run as run_v3
        threading.Thread(target=run_v3,args=(chart,),daemon=True).start()
        threading.Thread(target=run,args=(chart,),daemon=True).start()
        threading.Thread(target=stage_scanner_signals, daemon=True).start()
        threading.Thread(target=run_routing_restart_simulation, daemon=True).start()
    ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','8001'))),Handler).serve_forever()

