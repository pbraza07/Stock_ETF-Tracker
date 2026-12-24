"""Independent V4 research. Private paper records only; never calls a router."""
import json,re,time
from datetime import datetime
from urllib.request import Request
from broker_settings import sql
from order_worker import rows,read,quote_grant
from schwab_live_view import provider,valid_bars,net_return
from v3_forward import encoded
from v4_schwab import verify
from ath_guard import permitted
from routing_profit import EASTERN
import push_registry as push

URL='https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/rankfolio-independent/independent.json'
def fresh(d,now):
    return (0<=now-d['bar']<900 and d['bar']<=d['asOf']<=now and
        d['session']==datetime.fromtimestamp(now,EASTERN).date().isoformat() and now<d['close'])

def notify(d,now):
    if not fresh(d,now):return
    with push.db() as db:
        devices=db.execute('select * from devices where enabled=1').fetchall()
    for ident,value,registered,_ in devices:
        sub=json.loads(value)
        if sub.get('independentV4') is not True or registered>d['asOf']:continue
        for c in d['candidates']:
            s=c['symbol']
            if not re.fullmatch('[A-Z][A-Z0-9.-]{0,12}',s):continue
            key=str(d['bar']) if sub.get('allowMultipleDaily') else d['session']
            push.deliver(ident,sub,dict(id='independent-v4/'+s+'/'+key,symbol=s,
                title=f'V4 analyzing {s}',body=f"{s} · {c['setup']} · Research candidate only. No trade confirmed."))

def open_paper(owner,get,d,c):
    if not (c['eligible'] and c['earningsClear'] and c['p']>=.8 and c['ev']>=.35 and c['down']>=-2 and
            0<c['atr']<=4 and c['room']>=1.5 and re.fullmatch('[A-Z][A-Z0-9.]{0,12}',c['symbol'])):return
    v=dict(c,t=d['bar'],detected=d['asOf'])
    j=verify(get,v,dict(end=d['close']))
    if not j:return
    s=c['symbol'];q=get('/marketdata/v1/quotes',dict(symbols=s,fields='quote')).get(s,{})
    if q.get('realtime') is not True:return
    a=q['quote'];ask=a['askPrice'];bid=a['bidPrice'];now=int(time.time())
    if not (0<bid<=ask and 200*(ask-bid)/(ask+bid)<=.15 and 0<=time.time()-a['quoteTime']/1000<=15
            and ask==j['reference'] and fresh(d,now) and now<j['cutoff']):return
    payload=encoded(dict(symbol=s,setup=c['setup'],bar=d['bar'],score=c['p'],published=now,
                         entryAt=(now//300+1)*300,expiry=d['expiry'],athGuard=j.get('athGuard')))
    sql(f"""INSERT INTO rankfolio.independent_paper(owner_id,symbol,bar,payload)
        SELECT owner_id,'{s}',{int(d['bar'])},convert_from(decode('{payload}','hex'),'UTF8')::jsonb
        FROM rankfolio.trading_settings WHERE owner_id='{owner}' AND NOT EXISTS(SELECT 1 FROM rankfolio.paper_sales_today ps WHERE ps.owner_id='{owner}' AND ps.ticker=translate('{s}','-/','..')) AND v4_sim_enabled_at<to_timestamp({int(d['bar'])})
        ON CONFLICT DO NOTHING;""")

def outcome(p,raw,now):
    valid=dict(valid_bars(raw,now*1000))
    lows={v['datetime']//1000:v['low'] for v in raw.get('candles',[]) if v.get('datetime') and v.get('low')}
    if p['entryAt'] not in valid:return dict(status='Pending')
    start=valid[p['entryAt']][0]
    guard=p.get('athGuard')
    if guard and not permitted(start,guard.get('priorHigh'),guard.get('technicalGrade') if 0<=p['entryAt']-guard.get('asOf',0)<=900 else None):
        return dict(status='Filtered',reason='All-time-high technical grade must exceed 85')
    target=start*1.01*1.0005/.9995
    stop=start*.985
    prev=None
    result=dict(status='Open',entry=start,target=target,stop=stop)
    for stamp,(o,high,mark) in valid.items():
        if stamp<p['entryAt']:continue
        if stamp>=p['expiry']:return dict(status='Gap')
        if prev and stamp!=prev+300:
            if datetime.fromtimestamp(stamp,EASTERN).strftime('%H:%M')!='09:30':return dict(status='Gap')
        prev=stamp
        reason=None
        if o>=target:reason='Target';mark=o
        elif lows[stamp]<=stop:reason='Stop';mark=min(o,stop)
        elif high>=target:reason='Target';mark=target
        elif stamp+300==p['expiry']:reason='Time'
        result.update(mark=mark,at=stamp+300,net=net_return(start,mark))
        if reason:
            result.update(status='Closed',reason=reason);break
    return result

def track(owner,get,now):
    for r in rows(f"SELECT payload FROM rankfolio.independent_paper WHERE owner_id='{owner}' AND NOT closed"):
        p=r['payload']
        if now<p['entryAt']+300:continue
        raw=get('/marketdata/v1/pricehistory',dict(symbol=p['symbol'],periodType='day',frequencyType='minute',frequency=5,
            startDate=p['entryAt']*1000,endDate=now*1000,needExtendedHoursData='false'))
        result=outcome(p,raw,now)
        blob=encoded(result)
        sql(f"""UPDATE rankfolio.independent_paper SET outcome=convert_from(decode('{blob}','hex'),'UTF8')::jsonb,
            closed={'TRUE' if result['status'] in ('Closed','Filtered') else 'FALSE'}
            WHERE owner_id='{owner}' AND symbol='{p['symbol']}' AND bar={int(p['bar'])} AND NOT closed""")

def run():
    last={}
    while True:
        try:
            now=int(time.time());et=datetime.fromtimestamp(now,EASTERN)
            if et.weekday()<5 and 930<=et.hour*100+et.minute<=1630:
                d={}
                try:
                    d=read(Request(URL+'?minute='+str(now//60)))
                    if fresh(d,now):notify(d,now)
                except Exception as e:print('Independent feed:',type(e).__name__,flush=True)
                for c in rows("""SELECT owner_id,v4_sim_enabled_at IS NOT NULL AS enabled FROM rankfolio.trading_settings s
                  JOIN rankfolio.broker_connection USING(owner_id) WHERE NOT reconnect_required AND
                  (v4_sim_enabled_at IS NOT NULL OR EXISTS(SELECT 1 FROM rankfolio.independent_paper p WHERE p.owner_id=s.owner_id AND NOT closed))"""):
                    try:
                        owner=c['owner_id']
                        new=c['enabled'] and d and fresh(d,now) and any(v['eligible'] for v in d['candidates'])
                        if not new and last.get(owner)==now//300:continue
                        _,token=quote_grant(owner);get=provider(token)
                        if last.get(owner)!=now//300:
                            track(owner,get,now);last[owner]=now//300
                        if new:
                            for v in d['candidates']:open_paper(owner,get,d,v)
                    except Exception as e:print('Independent paper:',type(e).__name__,flush=True)
        except Exception as e:print('Independent worker:',type(e).__name__,flush=True)
        time.sleep(45)

