"""Explicit, authenticated, read-only extended-history comparison.

No scheduler, scanner, strategy or order methods. No persistent writes.
The provider can omit overnight trades; returned candles are never fabricated.
"""
from schwab_technical_grades import FRAMES,sessions_for_day,day_of
from tos_candle_audit import provider_clock_audit

def extended_snapshot(get,symbol,now):
    # One request only. Regular quote/grade refresh remains untouched.
    payload=get("/marketdata/v1/pricehistory",dict(symbol=symbol.replace("-","/"),
        periodType="day",frequencyType="minute",frequency=5,
        startDate=(now-240*86400)*1000,endDate=now*1000,needExtendedHoursData="true"))
    sessions=sessions_for_day(day_of(now))
    result={}
    for frame,width in FRAMES.items():
        result[frame]=provider_clock_audit(payload,sessions,width,now,300)
    return {"provider":"Schwab","model":"extended-chart-clock-research","routingEligible":False,
            "nativeTosVerified":False,"asOf":now,"frames":result,
            "note":"One requested extended-history response; native overnight coverage is not guaranteed."}
