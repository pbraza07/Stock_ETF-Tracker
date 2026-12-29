"""Bounded read-only alternate-resolution probe, no production changes."""
import json
from urllib.error import HTTPError
from schwab_coverage_recovery import run_probe
from validate_extended_universe import BoundedHistory,CUTOFF,after_hours
import time

PLAN={s:("1H",) for s in ("ANT","BMO","BRK-A","PH","RY","TD","TM")}
PLAN.update({"AAPL":("1W","1Mo"),"JNJ":("1W","1Mo"),"ARM":("1W","1Mo"),"ABBV":("1Mo",)})
MAX_CALLS=26
def main():
    if not after_hours(time.time()):
        print("RF_RECOVERY_ABORT: outside validation window",flush=True);return 2
    client=BoundedHistory()
    def get(path,params):
        if client.calls>=MAX_CALLS:raise ValueError("Probe call budget exhausted")
        return client(path,params)
    completed={}
    stop=None
    for s,frames in PLAN.items():
        try:r=run_probe(get,s,CUTOFF,frames)
        except HTTPError as exc:
            r={"symbol":s,"error":"Schwab HTTP "+str(exc.code)}
            if exc.code in (401,403,429) or exc.code>=500:stop="provider unavailable"
        except Exception:
            r={"symbol":s,"error":"validation or authorization unavailable"};stop="validation unavailable"
        completed[s]=r
        print("RF_RECOVERY_SYMBOL "+json.dumps(r,allow_nan=False),flush=True)
        if stop:break
    print("RF_RECOVERY_SUMMARY "+json.dumps(dict(attempted=len(completed),requested=len(PLAN),calls=client.calls,interrupted=bool(stop),stopReason=stop,routingEligible=False)),flush=True)
    return 2 if stop else 0
