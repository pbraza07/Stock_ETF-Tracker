"""Reconstruct all-sector model positions from recorded observations."""
import io
from itertools import chain
import json
import math
import subprocess
from pathlib import Path

import pandas as pd
from current_stock_ranks import rank_snapshot

ROOT = Path(__file__).resolve().parents[1]
BASE = '3c5c60454b05ca36124ef755c0faad50983fe1e2'
SNAPSHOT = 'data/market_snapshot.csv'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def leader_runs():
    if git('rev-parse', '--is-shallow-repository').strip() == b'true':
        known = subprocess.run(['git', 'merge-base', '--is-ancestor', BASE, 'HEAD'], cwd=ROOT)
        if known.returncode:
            git('fetch', '--shallow-since=2026-11-29', 'https://github.com/pbraza07/Stock_ETF-Tracker.git', 'main')
    revisions = git('log', '--first-parent', '--reverse', '--format=%H', BASE+'..HEAD', '--', SNAPSHOT)
    for revision in [BASE, *revisions.decode().split()]:
        source = pd.read_csv(io.BytesIO(git('show', revision+':'+SNAPSHOT)))
        ranked, _, _ = rank_snapshot(source, 'Sustained momentum')
        stamp = git('show','-s','--format=%cI',revision).decode().strip()
        yield stamp, list(zip(ranked.Symbol, ranked.Score))


def model_runs(path, kind):
    for run in json.loads(path.read_text()).get('runs', []):
        meta = run.get('Metadata') or {}
        holdings = run.get('Holdings') or []
        if meta.get('Selection Policy') != 'Top 5 per sector' or not holdings:
            continue
        fields = {'Rank','Sector','Symbol',kind+' Score'}
        if all(fields <= row.keys() for row in holdings):
            yield meta.get('Ranking Generated') or run.get('Timestamp'), [(row['Symbol'],row[kind+' Score']) for row in holdings]


def compile_history(runs):
    observations = {}
    for stamp, pairs in runs:
        if not stamp:
            continue
        ordered = sorted(((s,round(float(v),4)) for s,v in pairs if pd.notna(v) and math.isfinite(float(v))),key=lambda item:(-item[1],item[0]))
        if ordered:
            observations[pd.to_datetime(stamp, utc=True).isoformat()] = {s:i for i,(s,_) in enumerate(ordered,1)}
    previous = None
    events = []
    dates = sorted(observations)
    for stamp in dates:
        current = observations[stamp]
        if previous is not None:
            for symbol in sorted(previous.keys() | current.keys()):
                old,new = previous.get(symbol),current.get(symbol)
                if old != new:
                    events.append([stamp,symbol,old,new])
        previous = current
    return dict(first=dates[0] if dates else None,last=dates[-1] if dates else None,events=events[::-1])


def publish_history(data, out):
    runs = [leader_runs(), model_runs(data/'top12_recession_history.json','Recession'),
            model_runs(data/'top12_max_profit_history.json','Max Profit')]
    # Optional observations made by the isolated public historical refresh job.
    # The original source ledgers remain authoritative and unchanged.
    overlay = ROOT/'history-source/manifest.json'
    try: observations=json.loads(overlay.read_text()).get('observations',[])
    except (OSError,ValueError):observations=[]
    latest = []
    for mode, sequence in enumerate(runs):
        extra=[(r['at'],r['pairs'][mode]) for r in observations if r.get('at') and len(r.get('pairs',[]))==3]
        result = compile_history(chain(extra,sequence))
        (out/f'changes-{mode}.json').write_text(json.dumps(result,separators=(',',':')))
        latest.append(result['last'])
    return latest

