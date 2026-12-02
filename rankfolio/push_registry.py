"""Device delivery and encrypted checkpoints. Signal prices and device tokens are stored separately."""
import base64
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time
from urllib.parse import urlsplit
from urllib.request import urlopen
from urllib.error import HTTPError
from threading import Lock

FEED='https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/rankfolio-signals/'
DB=os.getenv('RF_DEVICE_DB','/tmp/rankfolio-devices.sqlite3')
LOCK=Lock()

def crypto(op,value):
    result=subprocess.run(['node',str(Path(__file__).with_name('push_crypto.cjs')),op],
                          input=json.dumps(value),text=True,capture_output=True,timeout=15,check=True)
    return json.loads(result.stdout)

def db():
    con=sqlite3.connect(DB,timeout=15)
    con.execute('create table if not exists devices(id text primary key, value text, updated real, enabled int)')
    con.execute('create table if not exists delivery(device text, event text, ts real, primary key(device,event))')
    con.execute('create table if not exists push_failures(ts real)')
    return con

def subscribe(sub,enabled):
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
        row=con.execute('select enabled from devices where id=?',(ident,)).fetchone()
        if not row or row[0]!=enabled:
            con.execute('insert or replace into devices values (?,?,?,?)',(ident,json.dumps(sub),time.time(),enabled))
    return ident

def deliver(ident,sub,msg):
    with db() as con:
        inserted=con.execute('insert or ignore into delivery values(?,?,?)',(ident,msg['id'],time.time())).rowcount
    if not inserted:return 204
    try:
        status=crypto('send',{'subscription':sub,'notification':msg})['status']
    except Exception:
        status=503
    with db() as con:
        if status>=300:con.execute('insert into push_failures values (?)',(time.time(),))
        if status in (404,410):con.execute('update devices set enabled=0,updated=? where id=?',(time.time(),ident))
        elif status>=300:con.execute('delete from delivery where device=? and event=?',(ident,msg['id']))
    return status

def status():
    crypto('config',{})
    with db() as con:
        count=con.execute('select count(*) from push_failures where ts>=?',(time.time()-86400,)).fetchone()[0]
    return dict(configured=True, failed=count)

def checkpoint(blob):
    with LOCK:
        if blob:
            rows=crypto('open',blob)
            with db() as con:
                con.executemany('insert into devices values(?,?,?,?) on conflict(id) do update set value=excluded.value,updated=excluded.updated,enabled=excluded.enabled where excluded.updated>devices.updated',rows)
        with db() as con:
            rows=con.execute('select * from devices').fetchall()
            con.execute('delete from push_failures where ts<?',(time.time()-86400,))
            con.execute('delete from delivery where ts<?',(time.time()-172800,))
        if any(r[3] for r in rows):
            try:
                with urlopen(FEED+'recent.json?scan='+str(int(time.time()//60)),timeout=10) as r:events=json.load(r)
            except HTTPError as exc:
                if exc.code!=404:raise
                events=[]
            for ident,sub,registered,enabled in rows:
                if not enabled:continue
                for e in events:
                    if e['time']<max(registered,time.time()-900):continue
                    msg=dict(id=e['id'],symbol=e['symbol'],title=e['symbol']+' '+e['side']+' · '+e['frame'],
                             body=f"${e['price']:.2f} · {' + '.join(e['indicators'])} · historical score {e['score']}%")
                    deliver(ident,json.loads(sub),msg)
        with db() as con:return crypto('seal',con.execute('select * from devices').fetchall())
