"""One complete market-hours scan, published to a separate history branch."""
import csv
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from threading import Event
from urllib.error import HTTPError
from quotes import chart
from technical_score import scorecard
from trade_signals import FRAMES, closed_bars, analyze

STATE=Path(os.getenv('RF_STATE','signal-data'))
SOURCES=[(5,'5m','60d'),(60,'60m','2y'),(1440,'1d','10y')]

STOP=Event()

def scan(symbol):
    if STOP.is_set():return symbol,-1,[],{}
    now=time.time()
    events=[]
    frames=0
    scores={}
    for source,interval,period in SOURCES:
        if STOP.is_set():break
        try:
            raw=chart(symbol,interval,period,int(now//300))
            for frame,(width,mins) in FRAMES.items():
                if width!=source:continue
                result=analyze(closed_bars(raw,width,mins,now),mins,now)
                scores[frame]=scorecard(raw,width,mins,now)
                if result['state']=='Ready':frames+=1
                for e in result['signals']:
                    events.append(dict(e,symbol=symbol,frame=frame,score=e['rate'],
                                       id=f"{symbol}/{frame}/{e['side']}/{e['time']}"))
        except HTTPError as exc:
            if exc.code==429:
                STOP.set()
                break
        except (OSError,ValueError,KeyError,TypeError,IndexError):pass
    return symbol,frames,events,scores

def main():
    import exchange_calendars as xc
    import pandas as pd
    now=pd.Timestamp.now(tz='UTC').floor('min')
    cal=xc.get_calendar('XNYS')
    # Include a final pass for the closing bar.
    initial_scan=os.getenv('GITHUB_EVENT_NAME') in ('push','workflow_dispatch')
    if not initial_scan and not any(cal.is_open_on_minute(now-pd.Timedelta(minutes=n)) for n in (0,1,5)):
        print('Exchange closed');return
    STATE.mkdir(parents=True,exist_ok=True)
    with (Path(__file__).resolve().parents[1]/'data/market_snapshot.csv').open() as f:
        symbols=sorted({r['Symbol'] for r in csv.DictReader(f) if r['Type']=='Stock'})
    last=STATE/'status.json'
    previous=json.loads(last.read_text()) if last.exists() else {}
    after=previous.get('cursor','')
    offset=next((i for i,s in enumerate(symbols) if s>after),0)
    symbols=symbols[offset:]+symbols[:offset]
    status={'cursor':after,'deferred':0,'started':int(now.timestamp()),'universe':len(symbols),'complete':0,'partial':0,'failed':[]}
    day=now.tz_convert('America/New_York').date().isoformat()
    zone=ZoneInfo('America/New_York')
    counts={'BUY':0,'SELL':0}
    recent=[]
    score_file=STATE/'scorecards.json'
    score_index=json.loads(score_file.read_text()) if score_file.exists() else {}
    score_index={s:score_index[s] for s in symbols if s in score_index}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for symbol,frames,events,scores in pool.map(scan,symbols):
            if scores:score_index.setdefault(symbol,{}).update(scores)
            if frames<0:
                status['deferred']+=1
                continue
            status['cursor']=symbol
            if frames==6:status['complete']+=1
            elif frames:status['partial']+=1
            else:status['failed'].append(symbol)
            file=STATE/(symbol+'.json')
            history=json.loads(file.read_text()) if file.exists() else []
            ids={e['id'] for e in history}
            for e in events:
                if e['id'] in ids:continue
                ids.add(e['id'])
                history.append(e)
                # A fresh transition only, including a short grace period for delayed scans.
                if 0<=time.time()-e['time']<=900 and e['active']:recent.append(e)
            if history:file.write_text(json.dumps(sorted(history,key=lambda e:e['time']),separators=(',',':')))
    feed=STATE/'recent.json'
    prior=json.loads(feed.read_text()) if feed.exists() else []
    feed.write_text(json.dumps(sorted([e for e in prior if e['time']>time.time()-86400]+recent,key=lambda e:e['time']),separators=(',',':')))
    for file in STATE.glob('*.json'):
        if file.stem in ('recent','status','scorecards'):continue
        for event in json.loads(file.read_text()):
            if datetime.fromtimestamp(event['time'],zone).date().isoformat()==day:
                counts[event['side']]+=1
    score_file.write_text(json.dumps(score_index,separators=(',',':')))
    status.update(finished=int(time.time()), signalDate=day, signals=counts, rateLimited=STOP.is_set())
    status['lastSuccess']=status['finished'] if status['complete']+status['partial'] else previous.get('lastSuccess')
    status['sessions']=[[int(cal.session_open(d).timestamp()),int(cal.session_close(d).timestamp())]
                        for d in cal.sessions_in_range(now.date(),now.date()+pd.Timedelta(days=10))]
    (STATE/'status.json').write_text(json.dumps(status))
    print(json.dumps(status))

if __name__=='__main__':main()
