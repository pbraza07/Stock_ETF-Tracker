"""Market-open 30M/1H inputs for the scanner shadow. No order access."""
from schwab_technical_grades import FRAMES, intraday_bars

PAIR = ("30M", "1H")

def align_pair(frames, regular, rows, sessions, cutoff):
    original = {}
    for frame in PAIR:
        original[frame] = frames[frame]
        r = regular["frames"][frame]
        grade = r.get("tosGrade")
        end = r["expectedClose"]
        bars = intraday_bars(rows, sessions, FRAMES[frame], cutoff)
        recent = []
        for stamp, high, low, close, volume in bars[-3:]:
            recent.append(dict(end=stamp, high=high, low=low, close=close, volume=volume))
        ready = bool(grade and r["fresh"] and grade["time"] == end
                     and r["contiguousBarCount"] >= 200)
        frames[frame] = dict(score=grade["score"] if ready else None,
            components=grade["components"] if ready else None,
            time=r["time"], expectedClose=end, strategyExpectedClose=end,
            bars=r["contiguousBarCount"], scoreAvailable=ready, fresh=r["fresh"],
            coverageVerified=ready, outsideSessionRecords=0,
            alignment="regular-market-open", recent=recent,
            missingRegularSourceBars=0 if ready else None)
    return original
