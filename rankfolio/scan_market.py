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
import technical_score_v1
import entry_setup_v1
from ath_guard import current_grade,evidence,observed_high
from entry_setup import entry_confirmation, entry_context
from entry_performance import ACTIVE, COST_PER_SIDE, LEDGER_FILE, daily_confirmation_plan, observations, record, reset_ledger, update_symbol
from market_clock import CLOSE_GRACE, INTERVAL, OFFSET
from quotes import chart
from technical_score import SCORE_FRAMES, completed_long_bars, long_scorecard, monthly_history, overhead_resistance, score_bars, scorecard
from trade_signals import FRAMES, closed_bars, analyze, ema

STATE=Path(os.getenv('RF_STATE','signal-data'))
SOURCES=[(5,'5m','60d'),(60,'60m','2y'),(1440,'1d','10y')]

STOP=Event()
SCHWAB_MODE=os.getenv('RANKFOLIO_SCANNER_PROVIDER','yahoo')=='schwab'
SCANNER_MODEL=os.getenv('RANKFOLIO_SCANNER_MODEL','current-directional')

def schwab_scan(symbol, now):
    from schwab_scanner_inputs import fetch, build
    try:
        payload=fetch(symbol)
        result=build(symbol,payload,int(time.time()),model=SCANNER_MODEL)
        if any(result['frames'][f]['status']!='ready' for f in ('30M','1H','4H')):
            wide=fetch(symbol,'wide')
            payload['wide']=wide['wide']
            result=build(symbol,payload,int(time.time()),model=SCANNER_MODEL)
        if not result['ready']:
            return symbol,0,[],{},[],{},[],{}
        scores=result['scores']
        return symbol,len(scores),result['events'],scores,result['weekly'],{},result['daily'],result['legacy']
    except HTTPError as exc:
        if exc.code==429:STOP.set()
    except (OSError,ValueError,KeyError,TypeError,IndexError):pass
    return symbol,0,[],{},[],{},[],{}


SECTOR_ETFS = {
    'communication services': 'XLC', 'telecommunications': 'XLC', 'consumer cyclical': 'XLY', 'consumer discretionary': 'XLY',
    'consumer defensive': 'XLP', 'consumer staples': 'XLP', 'energy': 'XLE',
    'financial services': 'XLF', 'finance': 'XLF', 'financials': 'XLF', 'healthcare': 'XLV', 'health care': 'XLV',
    'industrials': 'XLI', 'technology': 'XLK', 'information technology': 'XLK',
    'basic materials': 'XLB', 'materials': 'XLB', 'real estate': 'XLRE', 'utilities': 'XLU',
}


def benchmark_direction(symbol, now):
    try:
        if SCHWAB_MODE:
            from schwab_scanner_inputs import benchmark
            return benchmark(symbol,now)
        raw = chart(symbol, '1d', '3mo', now//300)
        closes = [close for _, close in closed_bars(raw,1440,1440,now)]
        if len(closes) < 21:
            return None
        trend = ema(closes,20)
        return closes[-1] > trend[-1] > trend[-2]
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


def performance_daily(raw, now):
    zone=ZoneInfo(raw['meta']['exchangeTimezoneName'])
    return [(datetime.fromtimestamp(stamp,zone).date(),high,low,close)
            for stamp,high,low,close,_ in closed_bars(raw,1440,1440,now,ohlcv=True)]


def scan(symbol, previous_monthly=None, track_performance=False):
    if STOP.is_set():return symbol,-1,[],{},[],{},[],{}
    now=time.time()
    if SCHWAB_MODE:return schwab_scan(symbol,now)
    events=[]
    frames=0
    scores={}
    legacy={}
    weekly_bars=[]
    trade_bars={}
    daily_bars=[]
    daily_highs=[]
    previous_high=None
    for source,interval,period in SOURCES:
        if STOP.is_set():break
        try:
            raw=chart(symbol,interval,period,int(now//300))
            if source==5 and track_performance:
                trade_bars=observations(raw)
            for frame,(width,mins) in FRAMES.items():
                if width!=source:continue
                result=analyze(closed_bars(raw,width,mins,now),mins,now)
                if frame in ('1H','1D'):
                    legacy[frame]=technical_score_v1.scorecard(raw,width,mins,now)
                scores[frame]=scorecard(raw,width,mins,now)
                if scores[frame]:frames+=1
                for e in result['signals']:
                    events.append(dict(e,symbol=symbol,frame=frame,score=e['rate'],
                                       id=f"{symbol}/{frame}/{e['side']}/{e['time']}"))
            if source==1440:
                previous_high=observed_high(raw,datetime.fromtimestamp(now,ZoneInfo("America/New_York")).date())
                if track_performance:
                    daily_bars=performance_daily(raw,now)
                daily_highs=[bar[1] for bar in closed_bars(raw,1440,1440,now,ohlcv=True)][-60:]
                weekly_bars=completed_long_bars(raw,'1W',now)
                legacy['1W']=technical_score_v1.score_bars(weekly_bars)
                scores['1W']=score_bars(weekly_bars)
            if source==5 and scores.get('15M'):
                legacy['15M']=technical_score_v1.scorecard(raw,5,15,now)
                if legacy['15M']:
                    legacy['15M']['entry']=entry_setup_v1.entry_context(raw,now)
                scores['15M']['entry']=entry_context(raw,now)
        except HTTPError as exc:
            if exc.code==429:
                STOP.set()
                break
        except (OSError,ValueError,KeyError,TypeError,IndexError):pass
    month_start=datetime.fromtimestamp(now, ZoneInfo('America/New_York')).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    if previous_monthly and previous_monthly.get('weights') and previous_monthly['time']>=month_start.timestamp():
        scores['1Mo']=previous_monthly
    elif not STOP.is_set():
        try:
            monthly=monthly_history(symbol,int(now//86400))
            scores['1Mo']=long_scorecard(monthly,'1Mo',now)
        except (OSError,ValueError,KeyError,TypeError,IndexError):
            pass
    entry = (scores.get('15M') or {}).get('entry')
    daily = scores.get('1D')
    for version,book in (('V1',legacy),('V2',scores)):
        context=(book.get('15M') or {}).get('entry')
        if context and context.get('close'):
            reference=max(context['close'],(context.get('trigger') or {}).get('close',0))
            context['athGuard']=evidence(chart,symbol,now,current_grade(book,now,version),reference,previous_high)
    if entry and entry.get('close') and daily and daily_highs:
        price = entry['close']
        resistance = overhead_resistance(daily_highs, price)
        entry['entryChecks'] = dict(atrPct=100*daily['atr']/price, resistance=resistance,
                                    roomPct=100*(resistance/price-1) if resistance else None)
    frames+=sum(bool(scores.get(frame)) for frame in ('1W','1Mo'))
    return symbol,frames,events,scores,weekly_bars[-120:],trade_bars,daily_bars,legacy

def grade_change(symbol, previous, current, now):
    fresh = [frame for frame, reading in current.items()
             if reading and (previous.get(frame) or {}).get('time',0)<reading['time']]
    if not fresh:
        return None
    if any(reading and (prior := previous.get(frame)) and prior.get('weights') != reading.get('weights')
           for frame, reading in current.items()):
        return None  # Establish a baseline before reporting changes under new weights.
    before = {f:r['score'] for f,r in previous.items() if r}
    after = before | {f:r['score'] for f,r in current.items()
             if r and r['time'] >= (previous.get(f) or {}).get('time',0)}
    if not before or not after or before==after:
        return None
    stamp=max(current[f]['time'] for f in fresh)
    return dict(kind='technical',symbol=symbol,time=now,before=before,after=after,
                id=f'{symbol}/technical/{now}/{stamp}')

def main():
    import exchange_calendars as xc
    import pandas as pd
    now=pd.Timestamp.now(tz='UTC').floor('min')
    cal=xc.get_calendar('XNYS')
    # Keep the closing bar eligible through the last quarter-hour slot.
    manual_scan=os.getenv('GITHUB_EVENT_NAME')=='workflow_dispatch' and os.getenv('RANKFOLIO_AUTOMATIC')!='true'
    started=int(now.timestamp())
    market_session=False
    if cal.is_session(now.date()):
        opening=int(cal.session_open(now.date()).timestamp())
        closing=int(cal.session_close(now.date()).timestamp())
        market_session=opening<=started<=closing+CLOSE_GRACE
    if not manual_scan and (not market_session or started % INTERVAL < OFFSET):
        print('Outside an automatic scan window');return
    STATE.mkdir(parents=True,exist_ok=True)
    with (Path(__file__).resolve().parents[1]/'data/market_snapshot.csv').open() as f:
        sectors={r['Symbol']: SECTOR_ETFS.get(r['Sector'].strip().lower())
                 for r in csv.DictReader(f) if r['Type']=='Stock'}
    symbols=sorted(sectors)
    last=STATE/'status.json'
    previous=json.loads(last.read_text()) if last.exists() else {}
    scan_slot=started//INTERVAL if market_session and started % INTERVAL >= OFFSET else None
    digest_slot=started//1800 if market_session else None
    if not manual_scan and previous.get('scanSlot')==scan_slot and previous.get('lastSuccess')==previous.get('finished') and not previous.get('rateLimited'):
        print('This quarter-hour has already been scanned');return
    after=previous.get('cursor','')
    offset=next((i for i,s in enumerate(symbols) if s>after),0)
    symbols=symbols[offset:]+symbols[:offset]
    status={'cursor':after,'deferred':0,'started':int(now.timestamp()),'universe':len(symbols),'provider':'Schwab' if SCHWAB_MODE else 'Yahoo','complete':0,'partial':0,'failed':[]}
    day=now.tz_convert('America/New_York').date().isoformat()
    zone=ZoneInfo('America/New_York')
    daily_signals={'BUY':[],'SELL':[]}
    recent=[]
    score_file=STATE/'scorecards.json'
    score_index=json.loads(score_file.read_text()) if score_file.exists() else {}
    score_index={s:score_index[s] for s in symbols if s in score_index}
    ledger_file=STATE/LEDGER_FILE
    if ledger_file.exists():
        ledger=json.loads(ledger_file.read_text())
    else:
        historical=Path(__file__).with_name('historical_entry_signals.json')
        ledger={'startedAt':started,'rows':json.loads(historical.read_text()),'costBps':COST_PER_SIDE*20000}
    reset_ledger(ledger)
    for row in ledger['rows']:
        if row['status'] == 'noTrade' and row.get('reason') == 'No qualifying profit target at entry':
            row.update(status='pending', modeledReplay=True, exitPolicy='daily', target=None)
            row.pop('reason', None)
    records={(row['cohort'],row['id']):row for row in ledger['rows']}
    orders={}
    for row in records.values():
        orders.setdefault(row['symbol'],[]).append(row)
    tracked={symbol for symbol,rows in orders.items() if any(row['status'] in ACTIVE or row.get('entryPrice') for row in rows)}
    candidates=[]
    benchmarks = sorted({'SPY', 'QQQ'} | {etf for etf in sectors.values() if etf})
    with ThreadPoolExecutor(max_workers=3) as pool:
        directions = dict(zip(benchmarks, pool.map(benchmark_direction, benchmarks, [started]*len(benchmarks))))
    monthly_scores=[score_index.get(symbol,{}).get('1Mo') for symbol in symbols]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for symbol,frames,events,scores,weekly_bars,trade_bars,daily_bars,legacy in pool.map(
                scan,symbols,monthly_scores,(s in tracked for s in symbols)):
            if symbol in tracked:
                if SCHWAB_MODE:
                    # Preserve mark/exit observations for existing ledger rows; only
                    # the scanner's new-entry assessment uses the replacement feed.
                    try:
                        at=int(time.time())
                        tracked_raw=chart(symbol,'5m','60d',at//300)
                        tracked_daily=chart(symbol,'1d','10y',at//300)
                        update_symbol(orders[symbol],observations(tracked_raw),at,performance_daily(tracked_daily,at))
                    except (OSError,ValueError,KeyError,TypeError,IndexError):pass
                else:
                    update_symbol(orders[symbol],trade_bars,int(time.time()),daily_bars)
            if scores:
                previous_scores=score_index.setdefault(symbol,{})
                detected_at=int(time.time())
                prior_provider=(previous_scores.get('15M') or {}).get('provider')
                baseline=SCHWAB_MODE and (prior_provider!='Schwab' or (previous_scores.get('15M') or {}).get('model')!=SCANNER_MODEL)
                previous_for_rules={f:r for f,r in previous_scores.items() if r and r.get('provider')=='Schwab' and r.get('model')==SCANNER_MODEL} if SCHWAB_MODE else previous_scores
                if SCHWAB_MODE:
                    # On a new provider, preserve the old confirmation ID for dedupe,
                    # but don't combine old grades with new scores or compare transitions.
                    if baseline:
                        prior_confirmation=(previous_scores.get('15M') or {}).get('confirmation')
                        previous_scores.clear()
                        if prior_confirmation and scores.get('15M'):
                            scores['15M']['confirmation']=prior_confirmation
                    # Missing current frames must not inherit grades from the previous run.
                    previous_for_rules={f:r for f,r in previous_for_rules.items() if f in scores}

                if scores.get('15M'):
                    context = (legacy.get('15M') or {}).get('entry')
                    trigger = entry_setup_v1.confirmed_breakout(legacy, detected_at) if context else None
                    scores['15M']['v1Tracker'] = dict(context=context, confirmed=bool(trigger))
                entry = (scores.get('15M') or {}).get('entry')
                if entry:
                    sector_etf = sectors[symbol]
                    entry.setdefault('entryChecks', {}).update(
                        market={etf: directions.get(etf) for etf in ('SPY', 'QQQ', sector_etf) if etf},
                        sectorETF=sector_etf,
                    )
                grade_event=None if baseline else grade_change(symbol,previous_for_rules,scores,detected_at)
                entry_event=entry_confirmation(symbol,previous_for_rules,scores,detected_at,weekly_bars) if market_session and not baseline else None
                if market_session and not baseline:
                    old_event=entry_setup_v1.entry_confirmation(symbol,{},legacy,detected_at,weekly_bars)
                    if old_event:
                        daily_confirmation_plan(old_event,daily_bars)
                        old_event['entryRules']='three-frame-v1'
                        candidates.append(('v1-live',old_event))
                if entry_event:
                    daily_confirmation_plan(entry_event,daily_bars)
                    candidates.append(('live', entry_event))
                if market_session and not baseline:
                    lower=entry_confirmation(symbol,previous_for_rules,scores,detected_at,weekly_bars,minimum_score=70)
                    if lower:
                        daily_confirmation_plan(lower,daily_bars)
                        candidates.append(('comparison', lower))
                recent.extend(event for event in (grade_event,entry_event) if event)
                previous_confirmation=(scores.get('15M') or {}).get('confirmation') or (previous_scores.get('15M') or {}).get('confirmation')
                if scores.get('15M') and (confirmation:=entry_event or previous_confirmation):
                    scores['15M']['confirmation']=confirmation
                if SCHWAB_MODE:
                    for frame in list(previous_scores):
                        if frame not in scores:previous_scores.pop(frame)
                for frame,reading in scores.items():
                    if reading and (previous_scores.get(frame) or {}).get('time',0)<=reading['time']:
                        previous_scores[frame]=reading
            if frames<0:
                status['deferred']+=1
                continue
            status['cursor']=symbol
            if frames==len(SCORE_FRAMES):status['complete']+=1
            elif frames:status['partial']+=1
            else:status['failed'].append(symbol)
            file=STATE/(symbol+'.json')
            history=json.loads(file.read_text()) if file.exists() else []
            ids={e['id'] for e in history}
            for e in events:
                if e['id'] in ids:continue
                ids.add(e['id'])
                history.append(e)
            if history:file.write_text(json.dumps(sorted(history,key=lambda e:e['time']),separators=(',',':')))
    for symbol in sorted(tracked.difference(symbols)):
        try:
            raw=chart(symbol,'5m','60d',int(time.time()//300))
            prices_as_of=int(time.time())
            daily=chart(symbol,'1d','10y',prices_as_of//300)
            update_symbol(orders[symbol],observations(raw),prices_as_of,performance_daily(daily,prices_as_of))
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            pass
    feed=STATE/'recent.json'
    prior=json.loads(feed.read_text()) if feed.exists() else []
    prior=[e for e in prior if e.get('kind') in ('technical','entry') and e['time']>time.time()-86400
           and (records.get(('live',e['id'])) or {}).get('status')!='skippedOpen']
    feed.write_text(json.dumps(sorted(prior+recent,key=lambda e:e['time']),separators=(',',':')))
    for file in STATE.glob('*.json'):
        if file.name==LEDGER_FILE or file.stem in ('recent','status','scorecards'):continue
        for event in json.loads(file.read_text()):
            if datetime.fromtimestamp(event['time'],zone).date().isoformat()==day:
                daily_signals[event['side']].append({
                    'symbol':event.get('symbol') or file.stem,
                    'time':event['time'],
                    'frame':event.get('frame'),
                })
    score_file.write_text(json.dumps(score_index,separators=(',',':')))
    counts={side:len(events) for side,events in daily_signals.items()}
    status.update(scanSlot=scan_slot, digestSlot=digest_slot, hasBaseline=bool(previous.get('lastSuccess')), scoreFrames=len(SCORE_FRAMES), finished=int(time.time()), signalDate=day, signals=counts, dailySignals=daily_signals, rateLimited=STOP.is_set())
    status['lastSuccess']=status['finished'] if status['complete']+status['partial'] else previous.get('lastSuccess')
    status['sessions']=[[int(cal.session_open(d).timestamp()),int(cal.session_close(d).timestamp())]
                        for d in cal.sessions_in_range(now.date(),now.date()+pd.Timedelta(days=10))]
    (STATE/'status.json').write_text(json.dumps(status))
    published=int(time.time())
    for cohort,event in candidates:
        key=(cohort,event['id'])
        if key in records:
            continue
        row=record(event,published,cohort)
        records[key]=row
        orders.setdefault(row['symbol'],[]).append(row)
        update_symbol(orders[row['symbol']],{},published)
    ledger.update(rows=sorted(records.values(),key=lambda row:(-row['publishedAt'],row['id'])),updatedAt=published)
    ledger_file.write_text(json.dumps(ledger,separators=(',',':')))
    print(json.dumps(status))

if __name__=='__main__':main()


