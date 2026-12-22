"""Read-only per-owner Schwab streaming, bounded to the active service and device lease."""
import json, re, subprocess, threading, time
from pathlib import Path
from schwab_card_quotes import ORIGIN, STOCK, TOKEN, quote_owner, quote_session, reply, RENEW_BEFORE_SECONDS, ERRORS, provider, number
from schwab_market_check import AuthorizationUnavailable, authorized_grant
FUTURE=re.compile(r'/ (?:ES|YM|NQ)[FGHJKMNQUVXZ][0-9]{2,4}'.replace(' ',''))
LOCK=threading.Lock()
STREAMS={}
MAX_OWNERS=1
LEASE=90
def valid_symbol(s):
    return isinstance(s,str) and bool(STOCK.fullmatch(s) or FUTURE.fullmatch(s))
def stamp(v,now):
    return v if type(v) is int and 0<v<=now+5000 else None
def normalize(service,row,previous,now):
    """Never advance the last trade timestamp using a bid/ask-only update."""
    if row.get('delayed') is not False: return None
    future=service=='LEVELONE_FUTURES'
    qtime=stamp(row.get('10' if future else '34'),now)
    trade=stamp(row.get('11' if future else '35'),now)
    result=dict(previous or {})
    if trade and number(row.get('3')) and row['3']>0 and trade>=(result.get('at') or 0):
        result.update(price=row['3'],at=trade,realtime=True,stream=True)
    if qtime and qtime>=(result.get('quoteAt') or 0):
        # Both sides must be observed in the same update to avoid crossed or stale sides.
        bid,ask=row.get('1'),row.get('2')
        if number(bid) and number(ask) and 0<bid<=ask:
            result.update(quoteAt=qtime,bid=bid,ask=ask)
    return result or None

class Stream:
    def __init__(self,owner,symbols):
        self.owner=owner;self.symbols=symbols;self.touch=time.monotonic()
        self.status='connecting';self.rows={};self.process=None;self.last_archive=0;self.lock=threading.Lock();self.stop=False
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def update(self,symbols):
        with self.lock:
            self.touch=time.monotonic()
            if symbols!=self.symbols:
                self.symbols=symbols
                self.rows={k:v for k,v in self.rows.items() if k in symbols}
                if self.process and self.process.poll() is None:
                    try:self.process.stdin.write(json.dumps({'symbols':[s.replace('-','/') if not s.startswith('/') else s for s in symbols]})+'\n');self.process.stdin.flush()
                    except OSError:pass
    def run(self):
        retries=0
        while not self.stop and time.monotonic()-self.touch<LEASE:
            process=None
            try:
                try:_,token=authorized_grant(self.owner)
                except AuthorizationUnavailable:
                    from order_worker import quote_grant
                    _,token=quote_grant(self.owner)
                preferences=provider(token)('/trader/v1/userPreference',{})
                streams=preferences.get('streamerInfo') or []
                if not streams:raise ValueError('stream preferences unavailable')
                process=subprocess.Popen(['node',str(Path(__file__).with_name('schwab_stream_live.js'))],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
                with self.lock:
                    self.process=process;self.status='connecting';self.rows={}
                    process.stdin.write(json.dumps({'stream':streams[0],'accessToken':token,'symbols':[s.replace('-','/') if not s.startswith('/') else s for s in self.symbols]})+'\n');process.stdin.flush()
                # Child is terminated on lease expiry even without provider messages.
                def watchdog():
                    while process.poll() is None:
                        if self.stop or time.monotonic()-self.touch>=LEASE:
                            process.terminate();break
                        time.sleep(2)
                threading.Thread(target=watchdog,daemon=True).start()
                for line in process.stdout:
                    msg=json.loads(line)
                    with self.lock:
                        if 'status' in msg:
                            self.status=msg['status'];retries=0 if self.status=='connected' else retries
                        else:
                            row=msg.get('row') or {};symbol=row.get('key','')
                            if not symbol.startswith('/'):symbol=symbol.replace('/','-')
                            if symbol not in self.symbols:continue
                            val=normalize(msg.get('service'),row,self.rows.get(symbol),int(time.time()*1000))
                            if val is not None:self.rows[symbol]=val
                            elif row.get('delayed') is True:self.rows.pop(symbol,None)
                process.wait(timeout=3)
            except AuthorizationUnavailable:
                self.status='authorization required';break
            except ERRORS:self.status='unavailable'
            finally:
                if process and process.poll() is None:process.terminate()
                with self.lock:self.process=None;self.rows={};self.status='reconnecting' if self.status!='authorization required' else self.status
            retries+=1
            for _ in range(min(30,2**min(retries,5))):
                if self.stop or time.monotonic()-self.touch>=LEASE:break
                time.sleep(1)
        self.stop=True
    def snapshot(self):
        with self.lock:
            out={'status':self.status,'quotes':dict(self.rows)}
            now=int(time.time())
            if now-self.last_archive>=30 and (now//900+1)*900-now<=90:
                self.last_archive=now
                def archive():
                    try:
                        from schwab_history_research import record_spreads
                        record_spreads(self.owner,out['quotes'],now)
                    except ERRORS:pass
                threading.Thread(target=archive,daemon=True).start()
            return out

def request(handler):
    if handler.headers.get('Origin')!=ORIGIN:return reply(handler,403,{'error':'Origin rejected'})
    auth=handler.headers.get('Authorization','')
    if not auth.startswith('Bearer '):return reply(handler,401,{'error':'Connect Schwab'})
    token=auth[7:]
    try:
        owner=quote_owner(token,int(time.time()))
        if not owner:return reply(handler,401,{'error':'Connect Schwab'})
        length=int(handler.headers.get('Content-Length','0'))
        if not 0<length<=2048:return reply(handler,400,{'error':'Invalid stream request'})
        symbols=json.loads(handler.rfile.read(length))
        if not isinstance(symbols,list) or not 1<=len(symbols)<=50 or not all(valid_symbol(s) for s in symbols):return reply(handler,400,{'error':'Invalid stream symbols'})
        symbols=sorted(set(symbols))
        with LOCK:
            for key in list(STREAMS):
                if STREAMS[key].stop:STREAMS.pop(key)
            existing=STREAMS.get(owner)
            if not existing:
                if len(STREAMS)>=MAX_OWNERS:return reply(handler,429,{'error':'Stream capacity; REST quotes remain available'})
                existing=STREAMS[owner]=Stream(owner,symbols)
            else:existing.update(symbols)
        match=TOKEN.fullmatch(token);now=int(time.time())
        renewal=quote_session(match[1],now) if int(match[2])-now<=RENEW_BEFORE_SECONDS else None
        return reply(handler,200,existing.snapshot(),renewed_session=renewal)
    except ERRORS:return reply(handler,503,{'error':'Streaming unavailable; REST quotes remain available'})
