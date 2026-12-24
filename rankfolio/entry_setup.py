"""Regular-session price breakout metadata for the stock entry badge."""
from datetime import datetime, timedelta
from functools import lru_cache
from math import floor, isfinite
from statistics import mean
from zoneinfo import ZoneInfo
from ath_guard import permitted

EASTERN = ZoneInfo("America/New_York")
LOOKBACK = 20
ENTRY_MIN_SCORE = 75
ENTRY_WEIGHTS = {"1H": 25, "1D": 25, "30M": 20, "15M": 15, "1W": 10, "1Mo": 5}
ENTRY_FRAMES = tuple(ENTRY_WEIGHTS)


@lru_cache(maxsize=8)
def session_bounds(day):
    import exchange_calendars as xc

    calendar = xc.get_calendar("XNYS")
    return tuple(
        (int(calendar.session_open(session).timestamp()), int(calendar.session_close(session).timestamp()))
        for session in calendar.sessions_in_range(day - timedelta(days=14), day + timedelta(days=14))
    )


def bar_closes(start, end, width):
    return (*range(start + width, end, width), end)


def entry_context(raw, now):
    local = datetime.fromtimestamp(now, EASTERN)
    sessions = session_bounds(local.date())
    slots = [(stamp, start) for start, end in sessions for stamp in bar_closes(start, end, 900)]
    completed = [(stamp, start) for stamp, start in slots if stamp <= now]
    time, session = completed[-1]
    next_close = next(stamp for stamp, _ in slots if stamp > now)
    monday = (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    expected = {
        "1W": int(monday.timestamp()),
        "1Mo": int(local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()),
        "30M": max(stamp for start, end in sessions for stamp in bar_closes(start, end, 1800) if stamp <= now),
        "1D": max(end for _, end in sessions if end <= now),
        "1H": max(stamp for start, end in sessions for stamp in bar_closes(start, end, 3600) if stamp <= now),
        "15M": time,
    }
    # Allow one bar for publishing delay, but expose the next expected close.
    result = dict(time=time, expected=expected, nextClose=next_close, expires=next_close + 900,
                  level=None, close=None, trigger=None, invalidated=None)
    quote = raw["indicators"]["quote"][0]
    observations = {
        stamp: (high, close)
        for stamp, high, low, close in zip(raw.get("timestamp", []), quote["high"], quote["low"], quote["close"])
        if all(isinstance(v, (int, float)) and isfinite(v) for v in (high, low, close))
        and 0 < low <= close <= high
    }
    bars = []
    for stamp, start in completed:
        ticks = [observations.get(t) for t in range(max(start, stamp - 900), stamp, 300)]
        bars.append((max(h for h, _ in ticks), ticks[-1][1]) if ticks and all(ticks) else None)
    if bars[-1]:
        result["close"] = bars[-1][1]
    if len(bars) <= LOOKBACK or not all(bars[-LOOKBACK-1:]):
        return result
    active = invalidated = None
    for i, (stamp, start) in enumerate(completed):
        if start != session or i < LOOKBACK:
            continue
        window = bars[i-LOOKBACK:i+1]
        if not all(window):
            active = None
            continue
        level = max(high for high, _ in window[:-1])
        close = window[-1][1]
        if active and close < active["level"]:
            invalidated = dict(time=stamp, level=active["level"], close=close)
            active = None
        if not active and close > level:
            active = dict(time=stamp, level=level, close=close)
            invalidated = None
    result.update(level=active["level"] if active else max(high for high, _ in bars[-LOOKBACK-1:-1]),
                  trigger=active, invalidated=invalidated)
    return result


def confirmed_breakout(readings, now, minimum_score=ENTRY_MIN_SCORE):
    """Return the active breakout when the stock badge's required checks pass."""
    context = (readings.get("15M") or {}).get("entry")
    if not context or now >= context["expires"] or context.get("invalidated"):
        return None
    trigger = context.get("trigger")
    if not trigger or not isfinite(context.get("level") or 0) or not context.get("level"):
        return None
    scores = {}
    for frame in ENTRY_FRAMES:
        reading = readings.get(frame) or {}
        score = reading.get("score")
        expected = context["expected"].get(frame)
        if expected is None or score is None or not isfinite(score) or reading.get("time", 0) < expected:
            if frame in ("1H", "1D", "15M"):
                return None
            continue
        scores[frame] = score
    if any(scores[frame] < minimum_score for frame in ("1H", "1D")):
        return None
    if sum(floor(score + 0.5) >= 70 for score in scores.values()) < 4:
        return None
    guard=context.get('athGuard')
    if guard is not None and not permitted(max(context.get('close') or 0,trigger.get('close') or 0),
                                         guard.get('priorHigh'),guard.get('technicalGrade')):
        return None
    return trigger


def weekly_exit_plan(reference, level, weekly_bars, detected_at):
    """Estimate a five-session target from completed weekly bars at confirmation."""
    day = datetime.fromtimestamp(detected_at, EASTERN).date()
    future = [end for start, end in session_bounds(day)
              if datetime.fromtimestamp(start, EASTERN).date() > day]
    plan = dict(reference=reference, invalidation=level, target=None,
                reviewBy=datetime.fromtimestamp(future[4], EASTERN).date().isoformat())
    if len(weekly_bars) < 15 or not reference or reference <= level:
        return dict(plan, reason="Insufficient weekly price history or no price cushion above the breakout.")

    ranges = [max(high-low, abs(high-previous[3]), abs(low-previous[3]))
              for previous, (_, high, low, _, _) in zip(weekly_bars, weekly_bars[1:])]
    atr = mean(ranges[:14])
    for true_range in ranges[14:]:
        atr = (13*atr + true_range)/14
    resistance = min((bar[1] for bar in weekly_bars[-13:] if bar[1] > reference), default=None)
    estimate = reference + atr
    if resistance is not None:
        estimate = min(estimate, resistance-.01)
    target = round(estimate, 2)
    ratio = (target-reference)/(reference-level)
    plan.update(weeklyAtr=round(atr, 2), resistance=resistance)
    if target <= reference or ratio < 1.5:
        return dict(plan, reason="The weekly target offers less than 1.5× the downside to the breakout level.")
    return dict(plan, target=target, rewardRisk=round(ratio, 2))


def entry_confirmation(symbol, previous, current, detected_at, weekly_bars=(), *, minimum_score=ENTRY_MIN_SCORE):
    if not (current.get("15M") or {}).get("entry"):
        return None
    # Match the archive merge, retaining an existing reading if the provider sends an older bar.
    readings = previous | {
        frame: reading for frame, reading in current.items()
        if reading and (previous.get(frame) or {}).get("time", 0) <= reading["time"]
    }
    trigger = confirmed_breakout(readings, detected_at, minimum_score)
    if not trigger:
        return None
    prior = (previous.get("15M") or {}).get("entry") or {}
    event_id = f'entry-confirmed/{symbol}/{trigger["time"]}'
    if ((previous.get("15M") or {}).get("confirmation") or {}).get("id") == event_id:
        return None
    # Evaluate the preceding reading as of its own candle to avoid re-alerting
    # when a scanner run temporarily arrives after the previous reading expired.
    prior_trigger = confirmed_breakout(previous, prior.get("time", detected_at), minimum_score)
    if prior_trigger and prior_trigger["time"] == trigger["time"]:
        return None
    context = readings["15M"]["entry"]
    plan = weekly_exit_plan(context.get("close"), trigger["level"], weekly_bars, detected_at)
    scores = {frame: reading["score"] for frame in ENTRY_FRAMES
              if (reading := readings.get(frame)) and reading["time"] >= context["expected"][frame]}
    weighted = round(sum(scores[f]*w for f, w in ENTRY_WEIGHTS.items())/100, 2) if len(scores)==6 else None
    return dict(kind="entry", symbol=symbol, time=detected_at, trigger=trigger,
                entryRules="six-frame-v2",
                id=event_id, exitPlan=plan, athGuard=context.get("athGuard"),
                scores=scores, weightedScore=weighted, entryChecks=context.get("entryChecks"))

