"""Evaluate the production rule on held-out bars with four-bar exits."""
import csv
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from quotes import chart
from trade_signals import FRAMES, closed_bars, analyze

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [(5,'5m','60d'), (60,'60m','2y'), (1440,'1d','10y')]

def test_symbol(symbol):
    counts = Counter()
    net = 0
    now = time.time()
    for source, interval, period in SOURCES:
        try:
            raw = chart(symbol,interval,period,int(now//86400))
        except (OSError,ValueError,TypeError,IndexError,KeyError):
            counts['missingSeries'] += 1
            continue
        for frame,(width,minutes) in FRAMES.items():
            if width != source:
                continue
            bars = closed_bars(raw,source,minutes,now)
            blocked = 0
            # Non-overlapping forward test windows. Only bars before each window inform rule selection.
            for lag in (160,80,0):
                end = len(bars)-lag
                if end < 400:
                    continue
                tested = analyze(bars[:end],minutes,now)
                locations = {t:i for i,(t,p) in enumerate(bars[end-80:end],end-80)}
                counts['windows'] += 1
                for event in tested['signals']:
                    idx = locations[event['time']]
                    if idx < blocked or idx+4 >= end:
                        continue
                    blocked = idx+4
                    move = (bars[idx+4][1]/bars[idx][1]-1)*(1 if event['side']=='BUY' else -1)
                    counts[event['side']] += 1
                    counts['wins'] += move > .001
                    net += move
    return dict(counts), net

if __name__=='__main__':
    with (ROOT/'data/market_snapshot.csv').open() as f:
        symbols = sorted({r['Symbol'] for r in csv.DictReader(f) if r['Type']=='Stock'})
    total=Counter()
    net=0
    qualifying=0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for count,move in pool.map(test_symbol,symbols):
            total.update(count)
            net+=move
            qualifying+=bool(count.get('BUY') or count.get('SELL'))
    n=total['BUY']+total['SELL']
    report=dict(asOf=datetime.now(timezone.utc).isoformat(),symbols=len(symbols),symbolsWithTrades=qualifying,
                **total,trades=n,hitRate=total['wins']/n if n else None,meanGrossReturn=net/n if n else None)
    print(json.dumps(report))
