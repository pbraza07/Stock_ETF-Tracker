"""Progressive *shadow* selection only; no strategy publication or order imports.
Historical coverage is necessary, never sufficient. Missing/current invalid
Schwab values leave the existing published grade untouched.
"""
from functools import lru_cache
from math import isfinite
from pathlib import Path
import json
from schwab_technical_grades import ALL_FRAMES, FRAMES, day_of, sessions_for_day, expected_series
from schwab_extended_scanner import MODEL, STRATEGY_MODEL, assess_payload, fetch_payload, expected_clock

@lru_cache(maxsize=1)
def evidence():
    root = Path(__file__).with_name('validation_reports')
    report = json.loads((root / '2026-12-28-schwab-universe.json').read_text())
    recovery = json.loads((root / '2026-12-28-schwab-coverage-recovery.json').read_text())
    if report['universeCount'] != 162 or report['authenticatedResults'] != 162:
        raise ValueError('Incomplete historical validation evidence')
    rows = {r['symbol']: {f: r['frameCoverage'].get(f) is True for f in ALL_FRAMES} for r in report['symbols']}
    if len(rows) != 162 or len(report['symbols']) != 162:
        raise ValueError('Invalid historical validation universe')
    for r in report['symbols']:
        rows[r['symbol']]['1H'] = r.get('strategy1HVerified') is True
    alternate = set()
    for r in recovery['results']:
        h = r.get('frames', {}).get('1H', {})
        if r['symbol'] in rows and h.get('coverageVerified') is True and h.get('disagreements') == 0 and h.get('contiguousBars', 0) >= 200:
            rows[r['symbol']]['1H'] = True
            alternate.add(r['symbol'])
    return rows, frozenset(alternate)

def valid_score(x):
    return type(x) in (int, float) and isfinite(x) and 0 <= x <= 100

def select(symbol, assessment, now, sessions, historical):
    """Pure selection: never relabel a stale score or publish a fallback as fresh."""
    timestamp = assessment.get('asOf')
    valid = (assessment.get('symbol') == symbol and assessment.get('provider') == 'Schwab'
             and assessment.get('model') == MODEL and assessment.get('routingEligible') is False
             and type(timestamp) is int and 0 <= now-timestamp <= 120)
    expected = expected_series(sessions, now)
    rows = {}
    for f in ALL_FRAMES:
        # Hourly strategy timing is regular market-open. Other intraday reads
        # preserve the replay model's chart-clock; never use them for routing.
        frame = (assessment.get('strategyFrames', {}) if f == '1H' else assessment.get('frames', {})).get(f, {})
        strategy_end = expected[f][-1] if expected[f] else None
        end = expected_clock(sessions, FRAMES[f], now) if f in FRAMES and f != '1H' else strategy_end
        reason = None
        if not valid: reason = 'stale-or-invalid-response'
        elif not historical.get(symbol, {}).get(f, False): reason = 'historical-coverage-not-verified'
        elif f == '1H' and frame.get('model') != STRATEGY_MODEL: reason = 'hourly-model-mismatch'
        elif end is None or frame.get('time') != end or frame.get('expectedClose') != end or frame.get('fresh') is not True: reason = 'candle-close-mismatch'
        elif frame.get('coverageVerified') is not True or type(frame.get('bars')) is not int or frame['bars'] < 200 or not valid_score(frame.get('score')): reason = 'current-coverage-insufficient'
        rows[f] = dict(source='existing-published' if reason else 'Schwab', score=None if reason else frame['score'],
                       time=None if reason else end, expectedClose=end, strategyExpectedClose=strategy_end,
                       keepPublishedGrade=bool(reason), reason=reason,
                       model=None if reason else (STRATEGY_MODEL if f=='1H' else MODEL),
                       chartClockCompatibleWithStrategy=bool(not reason and end == strategy_end),
                       routingEligible=False, nativeTOSParityVerified=False)
    return dict(symbol=symbol, asOf=now, mode='progressive-shadow', frames=rows,
                schwabCount=sum(r['source']=='Schwab' for r in rows.values()),
                fallbackCount=sum(r['keepPublishedGrade'] for r in rows.values()),
                routingEligible=False, publishedGradesChanged=False)

def snapshot(get, symbol, cutoff, *, clock):
    history, alternate = evidence()
    sessions = sessions_for_day(day_of(cutoff))
    # Outside the pinned scanner scope, no new provider calls.
    if symbol not in history:
        return select(symbol, {}, cutoff, sessions, history)
    minute, daily = fetch_payload(get, symbol, cutoff)
    assessment = assess_payload(symbol, minute, daily, cutoff, sessions)
    # Recovery is only attempted for the four proven symbols. No retries.
    if symbol in alternate and not assessment['strategyFrames']['1H']['coverageVerified']:
        wide = get('/marketdata/v1/pricehistory', dict(symbol=symbol.replace('-', '/'),
            periodType='day', frequencyType='minute', frequency=30,
            startDate=(cutoff-270*86400)*1000,endDate=cutoff*1000,needExtendedHoursData='false'))
        assessment = assess_payload(symbol, minute, daily, cutoff, sessions, wide=wide)
    now = int(clock())
    return select(symbol, assessment, now, sessions_for_day(day_of(now)), history)
