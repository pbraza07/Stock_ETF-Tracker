"""Private V4 confirmation of fresh public research signals. No direct orders."""
import time
from datetime import datetime
from urllib.request import Request
from broker_settings import sql
from order_worker import rows,read,quote_grant
from routing_inbox import READY
from schwab_live_view import number,provider,trades,daily_history,SYMBOL
from routing_profit import EASTERN,profit_exit_plan,one_percent_profit_plan
from v3_forward import encoded,quote_score
from ath_guard import grade,evidence

FEED='https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/refs/heads/main/data/v4-forward.json'
UNIVERSE=set('AAPL MSFT NVDA AMD AVGO ORCL CRM CSCO INTC QCOM AMZN TSLA HD MCD NKE SBUX GOOGL META NFLX DIS JPM BAC GS MS V MA JNJ LLY PFE MRK UNH ABBV XOM CVX WMT KO PEP COST CAT GE'.split())

def qualifies(v,now):
    x=v.get('x')
    return (v.get('status')=='Pending' and v.get('symbol') in UNIVERSE
        and type(v.get('t')) is int and type(v.get('detected')) is int
        and 0<=now-v['detected']<180 and v['t']<=v['detected'] and 0<=now-v['t']<900
        and number(v.get('p')) and .65<=v['p']<=1 and number(v.get('level')) and v['level']>0
        and isinstance(x,list) and len(x)==8 and all(number(n) for n in x)
        and 0<x[2]<=4 and x[3]>=1.5 and any(x[5:]))

def current_ask(get,symbol,signal):
    key=symbol.replace('-','/')
    data=get('/marketdata/v1/quotes',{'symbols':key,'fields':'quote'}).get(key) or {}
    now=time.time()
    q=quote_score(data,now,0)
    if not q:return None
    _,ask,stamp=q
    bid=data['quote']['bidPrice']
    if not (0<=now-stamp/1000<=30 and 0<=now-signal['barAt']<900 and
            now<signal['cutoff'] and 200*(ask-bid)/(ask+bid)<=.25 and
            signal['invalidation']<ask and signal['ceiling']>=ask*1.015
            and 0<signal['atr']<=ask*.04):
        return None
    return ask

def verify(get,v,regular):
    s=v['symbol'];now=int(time.time())
    bars=daily_history(get('/marketdata/v1/pricehistory',dict(symbol=s,periodType='year',
        frequencyType='daily',frequency=1,startDate=(now-370*86400)*1000,endDate=now*1000,
        needExtendedHoursData='false')))
    today=datetime.fromtimestamp(now,EASTERN).date()
    prior=[b for b in bars if 0<(today-b[0]).days<=365]
    if len(prior)<200 or (today-prior[-1][0]).days>5:return
    ranges=[max(h-l,abs(h-a[3]),abs(l-a[3])) for a,(_,h,l,c) in zip(prior,prior[1:])]
    atr=sum(ranges[:14])/14
    for r in ranges[14:]:atr=(13*atr+r)/14
    data=get('/marketdata/v1/quotes',{'symbols':s,'fields':'quote'}).get(s) or {}
    q=quote_score(data,time.time(),0)
    if not q:return
    _,ask,stamp=q
    ceiling=min((b[1] for b in prior if b[1]>ask),default=None)
    if not ceiling:return
    signal=dict(symbol=s,barAt=v['t'],detected=v['detected'],invalidation=v['level'],
        cutoff=regular['end']-600,ceiling=ceiling,atr=atr,score=v['p']*100,entryRules='v4-precision-1')
    if not current_ask(lambda *args:{s:data},s,signal):return
    at=int(time.time())
    plan=profit_exit_plan(ask,at,v['level'],prior,daily_only=True) or {}
    scores=v.get('technicalScores') or {}
    guard=dict(version=1,day=today.isoformat(),asOf=at,priorHigh=ceiling,
               technicalGrade=grade(scores,'V4'))
    signal.update(athGuard=guard,scores=scores,publishedAt=at,reference=ask,quoteAt=stamp,entryAt=(at//300+1)*300,
        profitStrategy='daily',profitExitPrice=plan.get('profitExitPrice') or one_percent_profit_plan(ask)['profitExitPrice'])
    return signal

def stage(owner,j):
    j.update(ownerId=owner,id=f"v4/{owner}/{j['symbol']}/{j['barAt']}")
    raw=encoded(j)
    count=sql(f"""WITH source AS (SELECT convert_from(decode('{raw}','hex'),'UTF8')::jsonb AS j),
      cfg AS (SELECT s.*,j FROM rankfolio.trading_settings s CROSS JOIN source WHERE owner_id='{owner}'
        AND to_timestamp((j->>'barAt')::bigint)>now()-interval '15 minutes'
        AND to_timestamp((j->>'detected')::bigint)>now()-interval '3 minutes'),
      paper AS (INSERT INTO rankfolio.v4_paper_signal(owner_id,signal_id,symbol,payload)
        SELECT owner_id,j->>'id',j->>'symbol',j||jsonb_build_object('cohort','v4-paper','status','open')
        FROM cfg WHERE NOT EXISTS(SELECT 1 FROM rankfolio.paper_sales_today ps WHERE ps.owner_id=cfg.owner_id AND ps.ticker=translate((j->>'symbol'),'-/','..')) AND v4_sim_enabled_at IS NOT NULL AND v4_sim_enabled_at<to_timestamp((j->>'barAt')::bigint)
        ON CONFLICT DO NOTHING RETURNING 1),
      live AS (INSERT INTO rankfolio.routing_signal(cohort,signal_id,published_at,payload)
        SELECT 'v4-live',j->>'id',to_timestamp((j->>'publishedAt')::bigint),j||jsonb_build_object('cohort','v4-live')
        FROM cfg WHERE enabled_at IS NOT NULL AND v4_live_enabled_at IS NOT NULL
        AND greatest(enabled_at,v4_live_enabled_at)<to_timestamp((j->>'barAt')::bigint)
        AND (j->>'symbol'=ANY(symbols) OR j->>'sector'=ANY(sectors))
        ON CONFLICT DO NOTHING RETURNING 1) SELECT count(*) FROM live;""")
    if int(count or 0):READY.set()

def replay(owner,get,now,aliases):
    records=rows(f"""SELECT payload FROM rankfolio.v4_paper_signal
        WHERE owner_id='{owner}' AND closed_at IS NULL ORDER BY signal_id""")
    modeled=trades(get,[r['payload'] for r in records],int(now*1000),aliases)
    for result in modeled:
        if not result.get('signalId') or result.get('unavailable'):
            continue
        data=encoded(result)
        sid=encoded(result['signalId'])
        sql(f"""UPDATE rankfolio.v4_paper_signal SET outcome=convert_from(decode('{data}','hex'),'UTF8')::jsonb,
            closed_at=CASE WHEN {( 'TRUE' if result.get('exitAt') or result.get('blocked') else 'FALSE')} THEN now() ELSE NULL END
            WHERE owner_id='{owner}' AND signal_id=(convert_from(decode('{sid}','hex'),'UTF8')::jsonb #>> '{{}}')
              AND closed_at IS NULL;""")



def run(chart):
    last={}
    while True:
        try:
            configs=rows("""SELECT s.owner_id, (v4_sim_enabled_at IS NOT NULL OR
              (v4_live_enabled_at IS NOT NULL AND enabled_at IS NOT NULL)) scanning,
              EXISTS(SELECT 1 FROM rankfolio.v4_paper_signal p WHERE p.owner_id=s.owner_id AND closed_at IS NULL) replay
              FROM rankfolio.trading_settings s JOIN rankfolio.broker_connection b USING(owner_id)
              WHERE NOT reconnect_required AND (v4_sim_enabled_at IS NOT NULL OR
              (v4_live_enabled_at IS NOT NULL AND enabled_at IS NOT NULL) OR
              EXISTS(SELECT 1 FROM rankfolio.v4_paper_signal p WHERE p.owner_id=s.owner_id AND closed_at IS NULL))""")
            now=int(time.time())
            for c in configs:
                owner=c['owner_id']
                try:
                    if c['replay'] and last.get(owner)!=now//300:
                        _,token=quote_grant(owner)
                        replay(owner,provider(token),now,{})
                        last[owner]=now//300
                    if not c['scanning']:continue
                    meta=chart('SPY','1m','1d',now//30)['meta']
                    regular=meta['currentTradingPeriod']['regular']
                    if not regular['start']<=now<regular['end']-600:continue
                    feed=read(Request(FEED+'?scan='+str(now//45)))
                    if feed.get('ready') is not True or not 0<=now-feed['asOf']<180:continue
                    candidates=[v for v in feed['rows'] if qualifies(v,now) and v['t']>regular['start']]
                    if candidates:
                        catalog=read('https://rankfolio.onrender.com/market.json')['stocks']
                        _,token=quote_grant(owner)
                        get=provider(token)
                        for v in candidates:
                            if v['symbol'] not in catalog:continue
                            j=verify(get,v,regular)
                            if j:
                                j['sector']=catalog[v['symbol']].get('sector')
                                stage(owner,j)
                except Exception as exc:print('V4 scan failed:',type(exc).__name__,flush=True)
        except Exception as exc:print('V4 worker failed:',type(exc).__name__,flush=True)
        time.sleep(45)

