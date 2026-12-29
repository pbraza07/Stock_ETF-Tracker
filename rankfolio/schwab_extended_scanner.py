"""Read-only scanner integration of the accepted provider-clock replay model.

Uses the same aggregation and score code as the historical comparison, but
does not turn research grades into order inputs. Coverage, freshness and
strategy-clock compatibility are separate evidence.
"""
from datetime import datetime, time as clock
from math import isfinite
from schwab_technical_grades import (
    ALL_FRAMES, FRAMES, normalize, calculate, expected_series, sessions_for_day, day_of,
)
from tos_candle_audit import CT, provider_clock_audit
from session_pair import session_diagnostics

MODEL = "extended-chart-clock-rfmodel"
STRATEGY_MODEL = "rfmodel-market-open-1h"
STRATEGY_4H_MODEL = "rfmodel-market-open-4h"

def expected_clock(sessions, width, cutoff):
    # Last fully elapsed chart-clock bucket intersecting a regular session.
    # A 4H bucket which ends at 17:00 is not complete at 16:00.
    for day, (start, end) in reversed(sorted(sessions.items())):
        if start >= cutoff:
            continue
        origin = int(datetime.combine(day, clock(), CT).timestamp())
        latest = origin + ((min(cutoff, end + width - 1) - origin) // width) * width
        if latest <= cutoff and latest > start and latest - width < end:
            return latest
    return None

def assess_payload(symbol, minute, daily, cutoff, sessions=None, *, wide=None):
    sessions = sessions if sessions is not None else sessions_for_day(day_of(cutoff))
    rows = normalize(minute, cutoff)
    long = calculate(minute, daily, sessions, cutoff, compare_tos=True)
    expected = expected_series(sessions, cutoff)
    frames = {}
    for frame, width in FRAMES.items():
        research = provider_clock_audit(minute, sessions, width, cutoff, 300) or {}
        end = expected_clock(sessions, width, cutoff)
        # Test continuous regular-session source minutes across the part of
        # the provider sequence actually used, not hypothetical overnight bars.
        samples = research.get("samples", [])
        latest = research.get("time")
        # The provider model uses the last 400 nonempty clock buckets. Derive
        # the same bucket boundaries from actual completed source records.
        buckets = set()
        for t in rows:
            if t + 300 > cutoff:
                continue
            origin = int(datetime.combine(day_of(t), clock(), CT).timestamp())
            stop = origin + ((t-origin)//width+1)*width
            if stop <= cutoff:
                buckets.add(stop)
        warm = sorted(buckets)[-400:]
        missing = 0
        if warm:
            for start, close in sessions.values():
                begin, finish = max(start,warm[0]-width),min(close,warm[-1],cutoff)
                if begin < finish:
                    missing += sum(t not in rows for t in range(begin,finish,300))
        score = research.get("score")
        finite = type(score) in (int,float) and isfinite(score) and 0 <= score <= 100
        # Extended records later than the last expected regular-session bucket
        # are a different observation; do not mark them as a live RTH score.
        fresh = latest is not None and latest == end
        enough = research.get("bars",0) >= 200
        frames[frame] = dict(score=score,time=latest,expectedClose=end,
            bars=research.get("bars",0),scoreAvailable=bool(finite and enough),
            fresh=fresh,missingRegularSourceBars=missing if warm else None,
            coverageVerified=bool(finite and enough and fresh and missing==0),
            outsideSessionRecords=research.get("outsideSessionRecords",0),
            strategyExpectedClose=expected[frame][-1] if expected[frame] else None,
            components=research.get("components"),nativeOvernightVerified=False)
    for frame in ("1D","1W","1Mo"):
        row=long["frames"][frame]; grade=row.get("tosGrade")
        frames[frame]=dict(score=grade["score"] if grade else None,time=row["time"],
            expectedClose=row["expectedClose"],bars=row["contiguousBarCount"],
            scoreAvailable=bool(grade),fresh=row["fresh"],
            coverageVerified=bool(grade and row["fresh"] and row["contiguousBarCount"]>=200),
            components=grade["components"] if grade else None)
    diagnostics = session_diagnostics(long, rows, sessions, cutoff)
    score_count=sum(v["scoreAvailable"] for v in frames.values())
    coverage_count=sum(v["coverageVerified"] for v in frames.values())
    # Preserve the accepted native-chart comparison exactly. The existing entry
    # rules expect hours beginning at 09:30 ET, not clock hours. Recompute that
    # input from complete regular-session candles; never relabel a chart score.
    strategy_frames = {f: dict(v) for f, v in frames.items()}
    strategy_frames["1H"] = dict(diagnostics["1H"], model=STRATEGY_MODEL)
    # The native chart-clock 4H bucket may end after the regular session.
    # Use the already-calculated, closed regular-session series for a
    # separate strategy-aligned research candidate. No additional API call.
    r4 = long["frames"]["4H"]
    g4 = r4.get("tosGrade")
    end4 = r4["expectedClose"]
    ready4 = bool(g4 and r4["fresh"] and g4["time"] == end4
                  and r4["contiguousBarCount"] >= 200)
    strategy_frames["4H"] = dict(
        score=g4["score"] if ready4 else None,
        components=g4["components"] if ready4 else None,
        time=r4["time"], expectedClose=end4, strategyExpectedClose=end4,
        bars=r4["contiguousBarCount"], scoreAvailable=ready4,
        fresh=r4["fresh"], coverageVerified=ready4,
        alignment="regular-market-open", model=STRATEGY_4H_MODEL,
        outsideSessionRecords=0, nativeOvernightVerified=False)

    recovery = None
    # Strict alternate resolution is opt-in for the shadow validator only.
    # It never replaces the existing chart comparison or a valid primary score.
    if wide is not None and not strategy_frames["1H"]["coverageVerified"]:
        from schwab_coverage_recovery import hourly_candidate
        recovery = hourly_candidate(minute,wide,sessions,cutoff)
        if recovery["coverageVerified"]:
            strategy_frames["1H"] = dict(
                recovery,model=STRATEGY_MODEL,alignment="regular-market-open",
                strategyExpectedClose=recovery["expectedClose"],
                bars=recovery["contiguousBars"],scoreAvailable=True,fresh=True,
                missingRegularSourceBars=None, outsideSessionRecords=0,
                routingEligible=False)
    chart_clock_mismatch = [f for f in ("15M", "30M", "1H")
        if frames[f]["time"] != frames[f]["strategyExpectedClose"]]
    clock_mismatch = [f for f in ("15M", "30M", "1H")
        if not strategy_frames[f]["coverageVerified"]
        or strategy_frames[f]["time"] is None
        or strategy_frames[f]["time"] != strategy_frames[f]["strategyExpectedClose"]]
    strategy_coverage = sum(v["coverageVerified"] for v in strategy_frames.values())
    return dict(symbol=symbol,provider="Schwab",model=MODEL,asOf=cutoff,
        sessionDiagnostics=diagnostics,alternate1H=recovery,
        frames=frames,strategyFrames=strategy_frames,chartClockMismatches=chart_clock_mismatch,
        strategyCoverageCount=strategy_coverage,allEightStrategyCovered=strategy_coverage==len(ALL_FRAMES),
        scoreCount=score_count,coverageCount=coverage_count,
        strategyClockMismatches=clock_mismatch,allEightScores=score_count==len(ALL_FRAMES),
        allEightCovered=coverage_count==len(ALL_FRAMES),routingEligible=False)

def fetch_payload(get, symbol, cutoff):
    alias=symbol.replace("-","/")
    minute=get("/marketdata/v1/pricehistory",dict(symbol=alias,periodType="day",
        frequencyType="minute",frequency=5,startDate=(cutoff-240*86400)*1000,
        endDate=cutoff*1000,needExtendedHoursData="true"))
    daily=get("/marketdata/v1/pricehistory",dict(symbol=alias,periodType="year",period=20,
        frequencyType="daily",frequency=1,needExtendedHoursData="false"))
    return minute,daily
