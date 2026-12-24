"""Device delivery and encrypted checkpoints. Signal prices and device tokens are stored separately."""
import base64
from datetime import datetime
from zoneinfo import ZoneInfo
import hashlib
import json
import math
import re
import os
from pathlib import Path
import sqlite3
import subprocess
import time
from urllib.parse import urlsplit
from urllib.request import urlopen
from urllib.error import HTTPError
from threading import Lock

from technical_score import SCORE_FRAMES
from trade_signals import FRAMES

FEED='https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/rankfolio-signals/'
DB=os.getenv('RF_DEVICE_DB','/tmp/rankfolio-devices.sqlite3')
LOCK=Lock()
MARKET_ZONE=ZoneInfo('America/New_York')

def crypto(op,value):
    result=subprocess.run(['node',str(Path(__file__).with_name('push_crypto.cjs')),op],
                          input=json.dumps(value),text=True,capture_output=True,timeout=15,check=True)
    return json.loads(result.stdout)

def db():
    con=sqlite3.connect(DB,timeout=15)
    con.execute('create table if not exists devices(id text primary key, value text, updated real, enabled int)')
    con.execute('create table if not exists delivery(device text, event text, ts real, primary key(device,event))')
    con.execute('create table if not exists push_failures(ts real)')
    con.execute('create table if not exists technical_delivery(device text, event text, symbol text, day text, ts real, primary key(device,event))')
    con.execute('create index if not exists technical_delivery_day on technical_delivery(device,symbol,day)')
    return con

GRADE_ALERT_MODES=('neutralBuy','any','buy','sell')


def grade_label(score):
    for threshold,label in ((85,'Strong Buy'),(70,'Buy'),(31,'Watch / Neutral'),(16,'Sell'),(0,'Strong Sell')):
        if score>=threshold:
            return label


def technical_notification(event, subscription):
    if event.get('kind')!='technical':
        return None
    selected=subscription.get('scoreFrames',tuple(FRAMES))
    before,after=event['before'],event['after']
    prior_frames=[f for f in selected if f in before]
    current_frames=[f for f in selected if f in after]
    if not current_frames or prior_frames!=current_frames:
        return None
    prior=int(sum(before[f] for f in prior_frames)/len(prior_frames)+.5)
    current=int(sum(after[f] for f in current_frames)/len(current_frames)+.5)
    previous_grade,grade=grade_label(prior),grade_label(current)
    mode=subscription.get('gradeAlertMode','neutralBuy')
    if previous_grade==grade:
        return None
    matches={
        'neutralBuy':31<=prior<=69 and current>=70,
        'any':True,
        'buy':current>=70,
        'sell':current<=30,
    }
    if not matches.get(mode,False):
        return None
    return dict(id=event['id'],symbol=event['symbol'],title=f"{event['symbol']} · {previous_grade} → {grade}",
                body=f"{event['symbol']} technical grade: {previous_grade} {prior}/100 → {grade} {current}/100 · "+', '.join(current_frames),
                marketDay=datetime.fromtimestamp(event['time'],MARKET_ZONE).date().isoformat())

def subscribe(sub,enabled):
    frames=sub.get('scoreFrames',tuple(FRAMES))
    if not isinstance(frames,(list,tuple)) or not frames or any(f not in SCORE_FRAMES for f in frames):
        raise ValueError('Invalid score timeframes')
    allow_multiple=sub.get('allowMultipleDaily',False)
    no_changes=sub.get('notifyNoChanges',False)
    if not isinstance(allow_multiple,bool) or not isinstance(no_changes,bool):
        raise ValueError('Invalid daily alert preference')
    mode=sub.get('gradeAlertMode','neutralBuy')
    if mode not in GRADE_ALERT_MODES:
        raise ValueError('Invalid technical grade alert mode')
    sub=dict(sub,gradeAlertMode=mode,scoreFrames=[f for f in SCORE_FRAMES if f in frames],allowMultipleDaily=allow_multiple,notifyNoChanges=no_changes)
    endpoint=sub['endpoint']
    url=urlsplit(endpoint)
    if url.scheme!='https' or url.port not in (443,None) or url.username or url.password or len(endpoint)>3000:
        raise ValueError()
    host=url.hostname or ''
    if not (host=='fcm.googleapis.com' or host=='web.push.apple.com' or host.endswith('.push.apple.com') or
            host=='updates.push.services.mozilla.com' or host.endswith('.notify.windows.com')):
        raise ValueError('Unsupported push service')
    for k,n in [('auth',16),('p256dh',65)]:
        if len(base64.urlsafe_b64decode(sub['keys'][k]+'==='))!=n:raise ValueError()
    ident=hashlib.sha256((endpoint+sub['keys']['auth']).encode()).hexdigest()
    with db() as con:
        row=con.execute('select enabled,value from devices where id=?',(ident,)).fetchone()
        if not row or row[0]!=enabled or json.loads(row[1])!=sub:
            con.execute('insert or replace into devices values (?,?,?,?)',(ident,json.dumps(sub),time.time(),enabled))
    return ident

def deliver(ident,sub,msg):
    with db() as con:
        con.execute('begin immediate')
        stamp=time.time()
        if 'marketDay' in msg:
            if not sub.get('allowMultipleDaily',False) and con.execute(
                'select 1 from technical_delivery where device=? and symbol=? and day=? limit 1',
                (ident,msg['symbol'],msg['marketDay'])
            ).fetchone():
                return 204
            inserted=con.execute('insert or ignore into technical_delivery values(?,?,?,?,?)',
                                 (ident,msg['id'],msg['symbol'],msg['marketDay'],stamp)).rowcount
        else:
            inserted=con.execute('insert or ignore into delivery values(?,?,?)',(ident,msg['id'],stamp)).rowcount
    if not inserted:return 204
    try:
        status=crypto('send',{'subscription':sub,'notification':msg})['status']
    except Exception:
        status=503
    with db() as con:
        if status>=300:con.execute('insert into push_failures values (?)',(time.time(),))
        if status in (404,410):con.execute('update devices set enabled=0,updated=? where id=?',(time.time(),ident))
        if status>=300:
            table='technical_delivery' if 'marketDay' in msg else 'delivery'
            con.execute(f'delete from {table} where device=? and event=?',(ident,msg['id']))
    if msg['id'].startswith('modeled-open/'):
        # Log only public modeled identifiers, not subscriptions or account data.
        print(f"RankFolio modeled opening push {msg['symbol']} {msg['id']} HTTP {status}",flush=True)
    return status

def status():
    crypto('config',{})
    with db() as con:
        count=con.execute('select count(*) from push_failures where ts>=?',(time.time()-86400,)).fetchone()[0]
    return dict(configured=True, failed=count)

def send_grade_digest(ident, subscription, registered, events, scan):
    slot, finished = scan.get('digestSlot'), scan.get('finished', 0)
    if slot is None or scan.get('lastSuccess') != finished or finished < registered or time.time()-finished > 1800:
        return
    day = scan['signalDate']
    digest_id = f'technical-digest/{slot}'
    with db() as con:
        if con.execute('select 1 from delivery where device=? and event=?',(ident,digest_id)).fetchone():
            return
        sent = con.execute('select event,symbol from technical_delivery where device=? and day=?',
                           (ident,day)).fetchall()
    event_ids = {event for event,_ in sent}
    symbols = {symbol for _,symbol in sent}
    allow_multiple = subscription.get('allowMultipleDaily',False)
    messages = []
    for event in sorted(events, key=lambda e:e['time']):
        if not max(registered,(slot-1)*1800) <= event['time'] <= finished:
            continue
        message = technical_notification(event,subscription)
        if not message or message['marketDay'] != day or message['id'] in event_ids:
            continue
        if not allow_multiple and message['symbol'] in symbols:
            continue
        messages.append(message)
        event_ids.add(message['id'])
        symbols.add(message['symbol'])
    if not messages and (not subscription.get('notifyNoChanges') or not scan.get('hasBaseline') or
                         scan.get('rateLimited') or scan.get('deferred')):
        return
    end = datetime.fromtimestamp(finished, MARKET_ZONE).strftime('%-I:%M %p ET')
    frames = ', '.join(subscription.get('scoreFrames',tuple(FRAMES)))
    if messages:
        transitions = '\n'.join(message['title'] for message in messages[:4])
        if len(messages)>4:
            transitions += f'\n+{len(messages)-4} more'
        title = f'RankFolio · {len(messages)} grade change' + ('s' if len(messages)!=1 else '')
        body = f'{end} · {frames}\n{transitions}'
    else:
        title = 'RankFolio · No grade changes'
        body = f'{end} · {frames}\nNo changes matched your settings among scanned stocks.'
    code = deliver(ident,subscription,dict(id=digest_id,title=title,body=body))
    if code < 300 and messages:
        with db() as con:
            con.executemany('insert or ignore into technical_delivery values(?,?,?,?,?)',
                           [(ident,m['id'],m['symbol'],day,time.time()) for m in messages])


def entry_notifications(events, now):
    messages = []
    for event in events:
        if event.get('kind') != 'entry' or not 0 <= now - event['time'] <= 1800:
            continue
        trigger = event['trigger']
        symbol = event['symbol']
        bar_time = datetime.fromtimestamp(trigger['time'], MARKET_ZONE).strftime('%-I:%M %p ET')
        plan = event.get('exitPlan')
        exit_summary = ''
        if plan and plan.get('period') == 'daily':
            target = plan.get('target')
            exit_summary = (f"Daily exit target ${target:,.2f}. "
                            if target is not None else "No qualifying daily exit target. ")
        rules=event.get('entryRules')
        criteria=('V2 signal published.' if rules=='six-frame-v2' else
                  'V1 signal published.' if rules in ('six-frame-v1','three-frame-v1') else 'Entry signal published.')
        messages.append((event['time'], dict(id=event['id'], symbol=symbol,
                         title=f'{symbol} · Entry confirmed',
                         body=exit_summary+f"15M closed at ${trigger['close']:,.2f} above ${trigger['level']:,.2f} at {bar_time}. "
                              +criteria+' Trade opening is a separate event.')))
    return messages


# Public scorecard openings are separate from scanner signals and broker fills.
# Keep the window through the opening day so after-hours publications and
# short interruptions do not silently lose the next-session opening alert.
MODELED_COHORTS={'live':'V2','v1-live':'V1'}

def modeled_open_notifications(performance, now):
    if not isinstance(performance,dict) or not isinstance(performance.get('rows'),list):
        return []
    today=datetime.fromtimestamp(now,MARKET_ZONE).date()
    messages={}
    for row in performance['rows']:
        if not isinstance(row,dict) or row.get('cohort') not in MODELED_COHORTS or row.get('status') not in ('open','target'):
            continue
        ident,symbol=row.get('id'),row.get('symbol')
        version=row.get('strategyVersion') or MODELED_COHORTS[row['cohort']]
        opened,price,target=row.get('entryAt'),row.get('entryPrice'),row.get('profitExitPrice')
        def valid(v):
            return type(v) in (int,float) and math.isfinite(v) and v>0
        if (not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9/_.:-]{1,160}',ident)
                or not isinstance(symbol,str) or not re.fullmatch(r'[A-Z][A-Z0-9.-]{0,14}',symbol)
                or version not in ('V1','V2')
                or not valid(opened) or not valid(price) or not 0<=now-opened<=16*3600):
            continue
        if datetime.fromtimestamp(opened,MARKET_ZONE).date()!=today:
            continue
        event_id=f'modeled-open/{version}/{ident}'
        # Target is the actual modeled exit price, not the stale signal target.
        when=datetime.fromtimestamp(opened,MARKET_ZONE).strftime('%-I:%M %p ET')
        body=f'{version} modeled entry ${price:,.2f} at {when}.'
        if valid(target):body+=f' Profit exit ${target:,.2f}.'
        if row['status']=='target':body+=' Model target subsequently hit.'
        body+=' Not a verified Schwab fill.'
        messages[event_id]=(opened,dict(id=event_id,symbol=symbol,title=f'{symbol} · {version} modeled trade opened',body=body))
    return sorted(messages.values(),key=lambda item:item[0])

def modeled_open_feed():
    with urlopen(FEED+'entry-performance.json?scan='+str(int(time.time()//60)),timeout=10) as response:
        return json.load(response)

def deliver_modeled_openings(rows,performance,now=None):
    entries=modeled_open_notifications(performance,time.time() if now is None else now)
    for ident,sub,registered,enabled in rows:
        if not enabled:continue
        subscription=json.loads(sub)
        # A subscription can be restored/re-registered after a service restart.
        # Catch up same-day openings for enabled devices even when its updated
        # timestamp is later than the opening; the event ledger prevents replay.
        for opened,message in entries:
            deliver(ident,subscription,message)

def run_modeled_open_alerts():
    print('RankFolio modeled trade opening alert worker started',flush=True)
    while True:
        try:
            # No broker API or order worker dependency. The checkpoint path
            # restores subscriptions after a restart, then both share dedup state.
            with db() as con:
                enabled=con.execute('select 1 from devices where enabled=1 limit 1').fetchone()
            if enabled:
                performance=modeled_open_feed()
                if LOCK.acquire(blocking=False):
                    try:
                        with db() as con:
                            rows=con.execute('select * from devices').fetchall()
                        deliver_modeled_openings(rows,performance)
                    finally:
                        LOCK.release()
        except Exception as error:
            print('RankFolio modeled opening alert retry:',type(error).__name__,flush=True)
        time.sleep(60)

def checkpoint(blob,events=None,scan=None):
    with LOCK:
        if blob:
            restored=crypto('open',blob)
            rows=restored if isinstance(restored,list) else restored['devices']
            with db() as con:
                if isinstance(restored,dict):
                    con.executemany('insert or ignore into delivery values(?,?,?)',restored.get('digests',[]))
                    con.executemany('insert or ignore into technical_delivery values(?,?,?,?,?)',restored['technicalDelivery'])
                con.executemany('insert into devices values(?,?,?,?) on conflict(id) do update set value=excluded.value,updated=excluded.updated,enabled=excluded.enabled where excluded.updated>devices.updated',rows)
        with db() as con:
            rows=con.execute('select * from devices').fetchall()
            con.execute('delete from push_failures where ts<?',(time.time()-86400,))
            con.execute('delete from delivery where ts<?',(time.time()-172800,))
            con.execute('delete from technical_delivery where ts<?',(time.time()-259200,))
        if any(r[3] for r in rows):
            if events is None:
                try:
                    with urlopen(FEED+'recent.json?scan='+str(int(time.time()//60)),timeout=10) as r:
                        events=json.load(r)
                except HTTPError as exc:
                    if exc.code!=404:raise
                    events=[]
            # Checkpoint also catches openings on the very scan that publishes
            # them, even if the independent notification worker was interrupted.
            try:
                deliver_modeled_openings(rows,modeled_open_feed())
            except Exception as error:
                print('RankFolio modeled opening checkpoint retry:',type(error).__name__,flush=True)
            entries=entry_notifications(events,time.time())
            for ident,sub,registered,enabled in rows:
                if not enabled:continue
                subscription=json.loads(sub)
                for detected_at,message in entries:
                    if detected_at>=registered:
                        deliver(ident,subscription,message)
                if scan is not None:
                    send_grade_digest(ident,subscription,registered,events,scan)
                    continue
                for e in events:
                    if e['time']<max(registered,time.time()-900):continue
                    msg=technical_notification(e,subscription)
                    if msg:deliver(ident,subscription,msg)
        with db() as con:
            return crypto('seal',dict(devices=con.execute('select * from devices').fetchall(),
                                      digests=con.execute("select * from delivery where event like 'technical-digest/%' or event like 'entry-confirmed/%' or event like 'independent-v4/%' or event like 'modeled-open/%' or event like 'fundamental-grade/%'").fetchall(),
                                      technicalDelivery=con.execute('select * from technical_delivery').fetchall()))
