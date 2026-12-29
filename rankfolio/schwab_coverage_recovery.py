"""Read-only alternate Schwab history research; no order or scanner imports.

Do not change the restored chart grades. A native alternate must independently
agree with complete primary bars and provide a fresh contiguous warmup.
"""
from datetime import datetime, time, timedelta, timezone
from math import isclose
from schwab_technical_grades import (
    ET, FRAMES, normalize, daily_bars, long_bars, intraday_bars,
    expected_series, period_key, day_of, sessions_for_day,
)
from tos_compatible_score import score_tos

MIN_BARS=200
MAX_BARS=400
MIN_OVERLAP=3

def _match(a,b):
    return all(isclose(x,y,rel_tol=1e-6,abs_tol=1e-6)
               for x,y in zip(a[1:4],b[1:4])) and a[4] is not None and b[4] is not None and a[4]==b[4]

def _tail(bars, expected):
    by_stamp={b[0]:b for b in bars}
    tail=[]
    for stamp in reversed(expected[-MAX_BARS:]):
        if stamp not in by_stamp:break
        tail.append(by_stamp[stamp])
    return list(reversed(tail))

def _assess(primary, alternate, expected, resolution):
    tail=_tail(alternate,expected)
    latest=alternate[-1][0] if alternate else None
    end=expected[-1] if expected else None
    # Compare all overlaps in the latest 400 expected buckets; a few isolated
    # valid timestamps are not enough to establish the alternate convention.
    recent=set(expected[-MAX_BARS:])
    p={r[0]:r for r in primary if r[0] in recent}
    matches=[(p[r[0]],r) for r in alternate if r[0] in p]
    disagreements=sum(not _match(a,b) for a,b in matches)
    qualified=latest is not None and latest==end and len(tail)>=MIN_BARS and len(matches)>=MIN_OVERLAP and disagreements==0
    grade=score_tos(tail) if qualified else None
    return dict(sourceResolution=resolution,time=latest,expectedClose=end,
                contiguousBars=len(tail),overlap=len(matches),disagreements=disagreements,
                coverageVerified=bool(grade),score=grade["score"] if grade else None,
                components=grade["components"] if grade else None,
                weights=grade["weights"] if grade else None, atr=grade["atr"] if grade else None,
                reason=("verified" if grade else "not enough contiguous bars" if len(tail)<MIN_BARS
                        else "stale candle" if latest!=end else "overlap insufficient or inconsistent"),
                routingEligible=False)

def hourly_candidate(minutes, wide, sessions, cutoff):
    p=intraday_bars(normalize(minutes,cutoff),sessions,FRAMES["1H"],cutoff)
    a=intraday_bars(normalize(wide,cutoff),sessions,FRAMES["1H"],cutoff,1800)
    return _assess(p,a,expected_series(sessions,cutoff)["1H"],"30m-regular")

def _native_bars(payload, frame, expected, cutoff, zone, convention):
    mapped={}
    expected_set=set(expected)
    for stamp,value in sorted(normalize(payload,cutoff).items()):
        label=datetime.fromtimestamp(stamp,zone).date()
        # Test explicit start/inside-period and next-period-boundary labeling,
        # not a fabricated timestamp. An independent OHLCV overlap selects
        # the only unambiguous mapping.
        if convention=="period-contains-label":
            boundary=period_key(label,frame)
        elif convention=="next-period-boundary":
            if frame=="1W" and label.weekday()!=0:continue
            if frame=="1Mo" and label.day!=1:continue
            boundary=label
        else:raise ValueError("Unknown native history convention")
        end=int(datetime.combine(boundary,time(),ET).timestamp())
        if end>cutoff or end not in expected_set:continue
        if end in mapped:return None
        mapped[end]=(end,*value)
    return sorted(mapped.values())

def long_candidate(daily,native,sessions,cutoff,frame):
    if frame not in ("1W","1Mo"):raise ValueError("Invalid native timeframe")
    primary=long_bars(daily_bars(normalize(daily,cutoff),sessions,cutoff),sessions,frame,cutoff)
    expected=expected_series(sessions,cutoff)[frame]
    outcomes=[];seen=set()
    for zone in (ET,timezone.utc):
        for conv in ("period-contains-label","next-period-boundary"):
            bars=_native_bars(native,frame,expected,cutoff,zone,conv)
            if bars is None:continue
            identity=tuple(bars)
            if identity in seen:continue
            seen.add(identity)
            r=_assess(primary,bars,expected,"native-"+frame)
            r["labelConvention"]=str(zone)+":"+conv
            outcomes.append(r)
    verified=[r for r in outcomes if r["coverageVerified"]]
    if len(verified)==1:return verified[0]
    return dict(coverageVerified=False,score=None,routingEligible=False,
                reason="ambiguous native labels" if len(verified)>1 else "no verified native sequence",
                candidates=outcomes)

def run_probe(get,symbol,cutoff,frames):
    # Read only the data required for requested diagnostics.
    alias=symbol.replace("-","/")
    sess=sessions_for_day(day_of(cutoff))
    def hist(**p):
        return get("/marketdata/v1/pricehistory",dict(symbol=alias,needExtendedHoursData="false",**p))
    results={}
    if "1H" in frames:
        m=hist(periodType="day",frequencyType="minute",frequency=5,startDate=(cutoff-240*86400)*1000,endDate=cutoff*1000)
        w=hist(periodType="day",frequencyType="minute",frequency=30,startDate=(cutoff-270*86400)*1000,endDate=cutoff*1000)
        results["1H"]=hourly_candidate(m,w,sess,cutoff)
    long=[f for f in ("1W","1Mo") if f in frames]
    if long:
        d=hist(periodType="year",period=20,frequencyType="daily",frequency=1)
        for f in long:
            n=hist(periodType="year",period=20,frequencyType={"1W":"weekly","1Mo":"monthly"}[f],frequency=1)
            results[f]=long_candidate(d,n,sess,cutoff,f)
    return dict(symbol=symbol,frames=results,routingEligible=False)
