"""Post-publication scanner audit. No order, notification, or signal mutations.
A single bounded candidate request per session slot; all others retain published
observations. Output is a standalone diagnostic artifact, never signal-data.
"""
import json
import os
import time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from scanner_progressive_client import compare
from schwab_technical_grades import ALL_FRAMES, day_of, expected_series, sessions_for_day

URL='https://rankfolio-quotes.onrender.com/api/scanner/progressive-preview'
# Leave time for OIDC and artifact writes under the workflow's 60-second cap.
BRIDGE_TIMEOUT_SECONDS=40

def fresh_cycle(status, now):
    finished=status.get('finished')
    return (type(finished) is int and 0 <= now-finished <= 120 and status.get('lastSuccess')==finished
            and status.get('scanSlot')==now//900 and not status.get('rateLimited'))

def identity():
    # Reuse the workflow's existing short-lived OIDC identity, not a broker grant.
    url=os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']+'&audience=rankfolio-checkpoint'
    req=Request(url,headers={'Authorization':'Bearer '+os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']})
    with urlopen(req,timeout=4) as response:return json.load(response)['value']

def candidate(symbol):
    req=Request(URL,data=json.dumps({'symbol':symbol}).encode(),headers={'Authorization':'Bearer '+identity(),'Content-Type':'application/json'})
    with urlopen(req,timeout=BRIDGE_TIMEOUT_SECONDS) as response:return json.load(response)

def run(status, scores, now, *, fetch=candidate, clock=time.time):
    # No provider or bridge call on manual/off-session, failed, stale or skipped scans.
    sessions=sessions_for_day(day_of(now)); session=sessions.get(day_of(now))
    active=bool(session and session[0]+900 <= now <= session[1]+899 and fresh_cycle(status,now))
    symbols=sorted(s for s,v in scores.items() if isinstance(v,dict))
    sample=symbols[(now//900)%len(symbols)] if active and symbols else None
    payload={}; source='not-requested'; latency=None; http_status=None
    if sample:
        started=time.monotonic()
        try:
            payload=fetch(sample)
            http_status=200
            source='received' if isinstance(payload,dict) and payload.get('mode')=='progressive-shadow' else 'invalid-response'
        except HTTPError as error:
            http_status=error.code
            error.close()
            source={401:'bridge-unauthenticated',403:'bridge-forbidden',429:'bridge-rate-limited',503:'bridge-service-unavailable'}.get(http_status,'bridge-http-error')
        except TimeoutError:source='bridge-timeout'
        except (OSError,ValueError,TypeError,KeyError):source='bridge-unavailable'
        finally:latency=round((time.monotonic()-started)*1000)
    observed=int(clock())
    expected=expected_series(sessions,now)
    counts={f:{'schwabCandidate':0,'publishedFallbackCurrent':0,'publishedFallbackUnverified':0} for f in ALL_FRAMES}
    sample_report=None
    for symbol in symbols:
        report=compare(symbol,scores[symbol],payload if symbol==sample else {},observed)
        for f,row in report['frames'].items():
            if row['source']=='Schwab-shadow':counts[f]['schwabCandidate']+=1
            else:
                old=row['published']; end=expected[f][-1] if expected[f] else None
                # Preserve original source and value, but label mismatched timestamps as unverified.
                if isinstance(old,dict) and end is not None and old.get('time')==end and type(old.get('score')) in (int,float) and 0<=old['score']<=100:
                    counts[f]['publishedFallbackCurrent']+=1
                else:counts[f]['publishedFallbackUnverified']+=1
        if symbol==sample:sample_report=report
    frame_evidence={}
    if sample_report and source=='received':
        # Only publish aggregate pass/hold reasons, never grade values or bars.
        raw=payload.get('frames',{})
        valid_payload=(isinstance(raw,dict) and payload.get('symbol')==sample
                       and payload.get('routingEligible') is False
                       and payload.get('publishedGradesChanged') is False
                       and type(payload.get('asOf')) is int and 0<=observed-payload['asOf']<=120)
        allowed={'chart-clock-mismatch','historical-coverage-not-verified','hourly-model-mismatch',
                 'four-hour-model-mismatch','candle-close-mismatch','current-coverage-insufficient',
                 'stale-or-invalid-response','unverified-shadow'}
        for f,row in sample_report['frames'].items():
            reason=row.get('reason')
            raw_frame=raw.get(f,{}) if valid_payload else {}
            frame_evidence[f]=dict(currentDataVerified=bool(isinstance(raw_frame,dict) and raw_frame.get('currentDataVerified') is True),
                strategyAlignedCandidate=row['source']=='Schwab-shadow',
                reason=reason if isinstance(reason,str) and reason in allowed else None if row['source']=='Schwab-shadow' else 'unverified-shadow')
    return dict(mode='production-scanner-shadow',asOf=observed,scanSlot=status.get('scanSlot'),active=active,
                publishedSymbols=len(symbols),sample=sample,bridgeStatus=source,bridgeHttpStatus=http_status,
                bridgeLatencyMs=latency,frameCounts=counts,sampleFrameEvidence=frame_evidence,
                comparison=sample_report,routingEligible=False,publishedGradesChanged=False)

def main():
    state=Path('signal-data')
    out=Path('progressive-cycle-audit.json')
    try:
        result=run(json.loads((state/'status.json').read_text()),json.loads((state/'scorecards.json').read_text()),int(time.time()))
    except (OSError,TypeError,ValueError,KeyError):
        result=dict(mode='production-scanner-shadow',bridgeStatus='published-data-unavailable',routingEligible=False,publishedGradesChanged=False)
    # Only aggregate diagnostic counts, no owner-scoped Schwab grades or bars in GitHub artifacts.
    public={k:v for k,v in result.items() if k!='comparison'}
    out.write_text(json.dumps(public,allow_nan=False,separators=(',',':')))
    print('Progressive scanner audit: '+json.dumps(public))

if __name__=='__main__':main()
