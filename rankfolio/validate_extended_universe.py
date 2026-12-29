"""One-shot authenticated validation of the pinned full scanner universe.

Never imports the order worker/scanner, writes DB rows or refreshes a grant.
A fixed completed historical cutoff avoids comparing symbols at different times.
Rate-limited after hours, no retries or automatic production activation.
"""
import json
import os
import time
from pathlib import Path
from datetime import datetime
from urllib.error import HTTPError
from schwab_technical_grades import ET, day_of, sessions_for_day
from schwab_extended_scanner import assess_payload, fetch_payload
from validate_schwab_grade_api import PriceHistoryOnly, existing_access_token, ValidationUnavailable

CUTOFF = 1798488480  # 2026-12-28 15:08 ET, accepted replay
EXPECTED_COUNT = 162
MAX_GETS = 2 * EXPECTED_COUNT
DELAY = 5.0  # <=12 additional price-history GETs/minute
MAX_RUNTIME = 13*60
BATCH_SIZE = 41

def selected_batch(universe, index, offset=0):
    if type(index) is not int or not 0 <= index < (len(universe)+BATCH_SIZE-1)//BATCH_SIZE:
        raise ValidationUnavailable("Invalid batch index")
    batch = universe[index*BATCH_SIZE:(index+1)*BATCH_SIZE]
    if type(offset) is not int or not 0 <= offset < len(batch):
        raise ValidationUnavailable("Invalid batch offset")
    return batch[offset:]


def after_hours(now):
    local=datetime.fromtimestamp(now,ET)
    # Only same-day evening validation, never share market-open burst capacity.
    return local.date()==day_of(CUTOFF) and 16<=local.hour<22

def symbols():
    names=Path(__file__).with_name("scanner_validation_symbols.txt").read_text().splitlines()
    import re
    if len(names)!=EXPECTED_COUNT or len(set(names))!=EXPECTED_COUNT or not all(
      re.fullmatch(r"[A-Z][A-Z0-9.-]{0,14}",s) for s in names):
        raise ValidationUnavailable("Universe mismatch")
    return names

class BoundedHistory:
    def __init__(self):
        self.start=time.monotonic()
        self.calls=0
        self.last=0
        self.token_time=0
        self.getter=None
    def __call__(self,path,params):
        if path!="/marketdata/v1/pricehistory" or self.calls>=MAX_GETS:
            raise ValidationUnavailable("Read-only budget exhausted")
        if not after_hours(time.time()) or time.monotonic()-self.start>MAX_RUNTIME:
            raise ValidationUnavailable("Validation window closed")
        time.sleep(max(0,DELAY-(time.monotonic()-self.last)))
        if self.getter is None or time.monotonic()-self.token_time>=60:
            # Reads the existing grant only; never refreshes, never logs it.
            try:
                token=existing_access_token()
            except Exception:
                raise ValidationUnavailable("FRESH_GRANT_UNAVAILABLE") from None
            self.getter=PriceHistoryOnly(token,delay=0)
            self.token_time=time.monotonic()
        self.last=time.monotonic()
        self.calls+=1
        return self.getter(path,params)

def run(get, universe, cutoff=CUTOFF, emit=print):
    attempted=score_pass=coverage_pass=clock_pass=strategy_coverage_pass=0
    failed=[]; started=time.monotonic()
    stop=None
    for symbol in universe:
        attempted+=1
        try:
            minute,daily=fetch_payload(get,symbol,cutoff)
            result=assess_payload(symbol,minute,daily,cutoff)
            score_pass+=int(result["allEightScores"])
            coverage_pass+=int(result["allEightCovered"])
            clock_pass+=int(not result["strategyClockMismatches"])
            strategy_coverage_pass+=int(result.get("allEightStrategyCovered",False))
            row={"symbol":symbol,"scoreCount":result["scoreCount"],"coverageCount":result["coverageCount"],
                "strategyClockMismatches":result["strategyClockMismatches"],
                "frames":{f:{k:v.get(k) for k in ("score","time","expectedClose","bars","coverageVerified","missingRegularSourceBars")} for f,v in result["frames"].items()}}
            row["model"]=result.get("model")
            row["chartClockMismatches"]=result.get("chartClockMismatches",[])
            row["strategyCoverageCount"]=result.get("strategyCoverageCount",0)
            row["strategy1H"]={k:v for k,v in result.get("strategyFrames",{}).get("1H",{}).items()
                if k in ("score","time","expectedClose","bars","coverageVerified","model")}
            row["sessionDiagnostics"]={f:dict(score=v["score"],time=v["time"],
                components=v["components"],lastBar=v["recent"][-1:])
                for f,v in result.get("sessionDiagnostics",{}).items()}
            if not result["allEightCovered"]:failed.append(symbol)
        except HTTPError as exc:
            row={"symbol":symbol,"error":"Schwab HTTP "+str(exc.code)}
            failed.append(symbol)
            if exc.code in (401,403,429) or exc.code>=500:stop="provider unavailable; no retries"
        except ValidationUnavailable as exc:
            reason = "fresh existing grant unavailable" if str(exc)=="FRESH_GRANT_UNAVAILABLE" else "validation limit or configuration unavailable"
            row={"symbol":symbol,"error":reason}
            failed.append(symbol);stop=reason
        except Exception:
            row={"symbol":symbol,"error":"Validation unavailable"}
            failed.append(symbol);stop="validation or authorization error"
        emit("RF_FULL_SYMBOL "+json.dumps(row,allow_nan=False))
        if stop:break
    summary=dict(universe=len(universe),attempted=attempted,allEightScores=score_pass,
        allEightCovered=coverage_pass,allEightStrategyCovered=strategy_coverage_pass,clockCompatible=clock_pass,failedSymbols=failed,
        interrupted=bool(stop),stopReason=stop,marketDataGetRequests=getattr(get,"calls",None),
        elapsedSeconds=round(time.monotonic()-started,1),routingEligible=False)
    emit("RF_FULL_SUMMARY "+json.dumps(summary))
    return summary

def main():
    if not after_hours(time.time()):
        print("RF_FULL_ABORT: outside validation window",flush=True)
        return 2
    try:
        universe=symbols()
        batch=int(os.environ.get("RF_VALIDATION_BATCH","0"))
        offset=int(os.environ.get("RF_VALIDATION_OFFSET","0"))
        selected=selected_batch(universe,batch,offset)
        print("RF_BATCH_START "+json.dumps(dict(index=batch,offset=offset,count=len(selected),symbols=selected,cutoff=CUTOFF)),flush=True)
        result=run(BoundedHistory(),selected,emit=lambda line:print(line,flush=True))
        return 0 if result["allEightStrategyCovered"]==len(selected) and result["clockCompatible"]==len(selected) and not result["interrupted"] else 2
    except Exception:
        print("RF_FULL_ABORT: validation unavailable",flush=True)
        return 2
