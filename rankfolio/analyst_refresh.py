"""Independently refresh verified analyst consensus and USD price targets."""
import csv
import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
SEED = ROOT / 'analyst_refresh.json'
ET = ZoneInfo('America/New_York')
SOURCE = 'Yahoo Finance analyst consensus'
LABELS = {'strong_buy': 'Strong Buy', 'buy': 'Buy', 'hold': 'Hold', 'sell': 'Sell', 'strong_sell': 'Strong Sell'}


def read_cache():
    return json.loads(SEED.read_text()) if SEED.exists() else {}


def stamp(value):
    try:
        return datetime.fromisoformat(value).astimezone(ET)
    except (ValueError, TypeError):
        try:
            return datetime.strptime(value.rsplit(' ', 1)[0], '%b %d, %Y %I:%M:%S %p').replace(tzinfo=ET)
        except (ValueError, AttributeError, TypeError):
            return datetime.min.replace(tzinfo=ET)


def display(value):
    return stamp(value).strftime('%b %d, %Y %I:%M:%S %p %Z')


def positive(value):
    try:
        n = float(value)
        return n if math.isfinite(n) and n > 0 else None
    except (ValueError, TypeError):
        return None


def fetch(symbol):
    import yfinance as yf
    ticker = yf.Ticker(symbol)
    out = {}
    try:
        frame = ticker.get_recommendations()
        recent = frame[frame['period'].eq('0m')]
        if len(recent) == 1:
            counts = [int(recent.iloc[0][k]) for k in ('strongBuy', 'buy', 'hold', 'sell', 'strongSell')]
            if min(counts) >= 0 and sum(counts):
                index = min(4, int(sum(i*c for i,c in enumerate(counts))/sum(counts)+0.5))
                out.update(rating=list(LABELS.values())[index], ratingSource=SOURCE+' (weighted recommendation summary)')
    except Exception:
        pass
    try:
        info = ticker.get_info() or {}
        if not out and positive(info.get('numberOfAnalystOpinions')):
            label = LABELS.get(str(info.get('recommendationKey', '')).lower())
            if label:
                out.update(rating=label, ratingSource=SOURCE)
        # Price-target currency must be explicitly USD; never mix currencies.
        if info.get('currency') == 'USD':
            targets = {k: positive(info.get(v)) for k,v in [('low','targetLowPrice'),('average','targetMeanPrice'),('high','targetHighPrice')]}
            if all(targets.values()) and targets['low'] <= targets['average'] <= targets['high']:
                out.update(targets=targets, targetSource=SOURCE)
    except Exception:
        pass
    now = datetime.now(timezone.utc).isoformat()
    if out.get('rating'):
        out['ratingChecked'] = now
    if out.get('targets'):
        out['targetChecked'] = now
    return out


def overlay(instrument, record):
    for checked, date, fields in [('ratingChecked','ratingDate',('rating','ratingSource')),('targetChecked','targetDate',('targets','targetSource'))]:
        if record.get(checked) and stamp(record[checked]) > stamp(instrument.get(date,'')) and all(record.get(k) for k in fields):
            instrument.update({k: record[k] for k in fields})
            instrument[date] = display(record[checked])


def refresh():
    with (ROOT.parent / 'data/default_universe.csv').open() as f:
        symbols = sorted({r['Symbol'] for r in csv.DictReader(f) if r['Type']=='Stock'})
    previous = read_cache().get('records', {})
    checked = {'ratings': 0, 'targets': 0}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for symbol, result in zip(symbols, pool.map(fetch, symbols)):
            if result:
                previous[symbol] = {**previous.get(symbol, {}), **result}
            checked['ratings'] += bool(result.get('rating'))
            checked['targets'] += bool(result.get('targets'))
    SEED.write_text(json.dumps({'attemptedAt': datetime.now(timezone.utc).isoformat(), 'total': len(symbols), 'succeeded': checked, 'records': previous}, indent=1, sort_keys=True)+'\n')
    print('Analyst verification:', checked, 'of', len(symbols))


if __name__ == '__main__':
    refresh()
