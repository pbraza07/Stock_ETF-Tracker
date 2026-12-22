"""Point-in-time V3 replay, research only; no order creation or publication."""
from bisect import bisect_right
from math import floor
from statistics import mean
from schwab_history_research import aggregate, day_of, DAYS, ET
from datetime import datetime,time as clock
from v3_technical_research import score_bars, overhead_resistance
from trade_signals import ema
from routing_profit import COST_PER_SIDE, profit_exit_plan, one_percent_profit_plan
WEIGHTS={'1H':25,'1D':25,'30M':20,'15M':15,'1W':10,'1M':5}
def clamp(v):return max(0,min(100,v))
def grade(base,spread):
    if spread is None:return None
    return floor(base+.10*clamp(100*(1-spread/.25))+.5)
def net(entry,exit):return 100*(exit*(1-COST_PER_SIDE)/(entry*(1+COST_PER_SIDE))-1)
def scoretuple(r):return (r[0],r[2],r[3],r[4],r[5])
def replay(intraday,daily,benchmark_rows,observations,days,now):
    cutoff=now-days*DAYS
    frames={f:aggregate(intraday if f in ('15M','30M','1H') else daily,f,now) for f in WEIGHTS}
    times={f:[r[0] for r in bars] for f,bars in frames.items()}
    benchmarks={k:aggregate(v,'1D',now) for k,v in benchmark_rows.items()}
    btimes={k:[r[0] for r in rows] for k,rows in benchmarks.items()}
    scorecache={}
    def reading(frame,end):
        i=bisect_right(times[frame],end)
        key=frame,i
        if key not in scorecache:scorecache[key]=score_bars([scoretuple(r) for r in frames[frame][max(0,i-400):i]])
        return scorecache[key],i
    def direction(symbol,end):
        i=bisect_right(btimes[symbol],end)
        if i<21:return None
        closes=[r[4] for r in benchmarks[symbol][max(0,i-63):i]];trend=ema(closes,20)
        return closes[-1]>trend[-1]>trend[-2]
    base_signals={};counts={'candidateBars':0,'completeBase':0,'observedLiquidity':0,'missingTechnical':0,'missingVolume':0,'missingMarket':0,'missingResistance':0}
    for bar in frames['15M']:
        end=bar[0]
        if end<cutoff:continue
        counts['candidateBars']+=1
        grades={};indices={}
        for f in WEIGHTS:grades[f],indices[f]=reading(f,end)
        local=datetime.fromtimestamp(end,ET)
        session_open=int(datetime.combine(local.date(),clock(9,30),ET).timestamp())
        missing_frame=False
        for f,width in [('15M',900),('30M',1800),('1H',3600)]:
            expected=session_open+(end-session_open)//width*width
            if local.time()==clock(16):expected=end
            if expected>session_open and (not indices[f] or times[f][indices[f]-1]!=expected):missing_frame=True
        if missing_frame or any(v is None for v in grades.values()):counts['missingTechnical']+=1;continue
        volume=grades['15M']['components'].get('Relative volume')
        if volume is None:counts['missingVolume']+=1;continue
        directions=[direction(k,end) for k in benchmarks]
        if not directions or any(v is None for v in directions):counts['missingMarket']+=1;continue
        price=bar[4];di=indices['1D']
        # Live V3 uses prior completed daily ATR and nearest overhead swing resistance.
        resistance=overhead_resistance([r[2] for r in frames['1D'][max(0,di-60):di]],price)
        if resistance is None:counts['missingResistance']+=1;continue
        atr=100*grades['1D']['atr']/price;room=100*(resistance/price-1)
        technical=sum(grades[f]['score']*w/100 for f,w in WEIGHTS.items())
        market=100*sum(directions)/len(directions)
        range_score=.5*clamp(100*atr)+.5*clamp(100*room)
        base=.40*technical+.20*volume+.15*market+.15*range_score
        counts['completeBase']+=1
        spread=observations.get(end)
        if spread is not None:counts['observedLiquidity']+=1
        base_signals[end]={'observed':grade(base,spread),'lowerBound':grade(base,.25),'neutralProxy':grade(base,.125),'upperBound':grade(base,0)}
    raw=[r for r in intraday if r[0]>=cutoff and r[0]+300<=now]
    daily_plan=[(day_of(r[0]),r[2],r[3],r[4]) for r in daily]
    signals={}
    for mode in ('observed','lowerBound','neutralProxy','upperBound'):
        # Transition only: missing data resets the trigger, but is not treated as a losing trade.
        last_ok=False;entries={}
        for end in (b[0] for b in frames['15M'] if b[0]>=cutoff):
            value=base_signals.get(end,{}).get(mode)
            if value is None:last_ok=False;continue
            ok=value>=75
            if ok and not last_ok:entries[end]=value
            last_ok=ok
        # Schedule a session-close signal at the first observed 09:30 next-session open;
        # do not shift ordinary intraday signals across missing bars.
        raw_times=[r[0] for r in raw]
        scheduled={}
        for signal,value in entries.items():
            index=bisect_right(raw_times,signal-1)
            if index<len(raw_times):
                first=raw_times[index]
                if first==signal or (datetime.fromtimestamp(signal,ET).time()==clock(16) and datetime.fromtimestamp(first,ET).time()==clock(9,30) and not any(day_of(signal)<d<day_of(first) for d,_,_,_ in daily_plan)):
                    scheduled[first]=(signal,value)
        trades=[];open_trade=None;last_bar=None;gaps=0;missed=0
        for i,r in enumerate(raw):
            t,o,h,l,c,_=r
            if open_trade:
                if last_bar and day_of(t)==day_of(last_bar[0]) and t!=last_bar[0]+300:
                    open_trade['status']='unresolved data gap';trades.append(open_trade);open_trade=None;gaps+=1
                elif last_bar and day_of(t)!=day_of(last_bar[0]) and (datetime.fromtimestamp(t,ET).time()!=clock(9,30) or any(day_of(last_bar[0])<d<day_of(t) for d,_,_,_ in daily_plan)):
                    open_trade['status']='unresolved data gap';trades.append(open_trade);open_trade=None;gaps+=1
            if not open_trade and t in scheduled:
                # Same exact timestamp as the next tradable five-minute bar open; never signal-bar close fills.
                prior=[b for b in frames['15M'] if b[0]<=t][-20:]
                level=max((b[2] for b in prior[:-1]),default=o)
                plan=profit_exit_plan(o,t,level,daily_plan,daily_only=True) or {}
                if plan.get('profitExitPrice') is None:plan=one_percent_profit_plan(o)
                open_trade={'signalAt':scheduled[t][0],'entryAt':t,'entry':o,'score':scheduled[t][1],'target':plan['profitExitPrice'],'exitPolicy':plan['profitStrategy'],'status':'open'}
                # Intrabar high of the entry bar is subsequent to its open; a touched limit is
                # a model assumption, not a guarantee of execution.
            elif t in scheduled:missed+=1
            if open_trade:
                if h>=open_trade['target']:
                    price=max(o,open_trade['target'])
                    open_trade.update(status='closed',exit=price,exitAt=t if o>=open_trade['target'] else t+300,netReturn=net(open_trade['entry'],price));trades.append(open_trade);open_trade=None
                else:open_trade.update(mark=c,markAt=t+300,markReturn=net(open_trade['entry'],c))
            last_bar=r
        if open_trade:trades.append(open_trade)
        closed=[t for t in trades if t['status']=='closed'];returns=[t['netReturn'] for t in closed]
        # No risk stop in this comparison: report open and unresolved exposure, not just profitable closes.
        signals[mode]={'signals':len(entries),'entries':len(trades),'closed':len(closed),'open':sum(t['status']=='open' for t in trades),
            'unresolved':gaps,'ignoredWhileOpen':missed,'unfilledSignals':max(0,len(entries)-len(trades)-missed),
            'targetHitRate':100*len(closed)/len(trades) if trades else None,
            'averageClosedNet':mean(returns) if returns else None,'openMarkReturn':open_trade.get('markReturn') if open_trade else None,
            'trades':trades[-50:]}
    return {'days':days,'coverage':counts,'firstBar':raw[0][0] if raw else None,'lastBar':raw[-1][0] if raw else None,
            'scenarios':signals,'frameBars':{f:len(rows) for f,rows in frames.items()},
            'method':'Fixed threshold 75, next 5-minute open, one position per symbol; existing daily profit target or 1% net fallback, 0.05% modeled cost per side; no stop/time exit. Upper/lower/neutral scenarios are liquidity sensitivity, not real historical spreads.'}
