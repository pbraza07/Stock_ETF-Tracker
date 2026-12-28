"""One-shot Schwab OHLCV validation. No orders, refresh, notifications, or DB writes.

Run in an isolated environment with an existing unexpired access token supplied
via RF_VALIDATION_ACCESS_TOKEN, or with the existing DATABASE_URL and storage
key injected by the owner through Render. Never launch quotes.py or workers.
"""
import argparse
import json
import os
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from schwab_technical_grades import ALL_FRAMES, snapshot

class ValidationUnavailable(Exception):
    pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def existing_access_token():
    provided=os.environ.get("RF_VALIDATION_ACCESS_TOKEN")
    if provided:
        return provided
    # SELECT only, no refresh or mutation. Refuse ambiguous owner selection.
    owner=os.environ.get("RF_VALIDATION_OWNER")
    if owner and not re.fullmatch(r"[0-9a-f]{64}",owner):
        raise ValidationUnavailable("Invalid validation owner")
    database_url=os.environ["DATABASE_URL"]
    try:
        import psycopg
    except ImportError as e:
        raise ValidationUnavailable("Read-only database driver unavailable") from e
    selection=" AND owner_id=%s" if owner else ""
    statement=("SELECT encode(encrypted_credentials,'hex') AS cipher "
        "FROM rankfolio.broker_connection WHERE NOT reconnect_required "
        "AND access_expires_at > now()+interval '5 minutes'"+selection+" LIMIT 2")
    try:
        with psycopg.connect(database_url,options="-c default_transaction_read_only=on",connect_timeout=8) as connection:
            with connection.cursor() as cursor:
                cursor.execute(statement,(owner,) if owner else ())
                rows=[{"cipher":row[0]} for row in cursor.fetchall()]
    except psycopg.Error as e:
        raise ValidationUnavailable("Read-only database connection unavailable") from e
    if len(rows)!=1:
        raise ValidationUnavailable("Need exactly one sufficiently fresh existing grant; no token refreshed")
    # Decrypt in a subprocess; emit only the access token to the private pipe,
    # never the refresh token or account identifiers, never logs.
    code="""const c=require('node:crypto'),fs=require('node:fs');
const b=Buffer.from(fs.readFileSync(0,'utf8'),'hex');
if(b[0]!==1)process.exit(2);
const d=c.createDecipheriv('aes-256-gcm',Buffer.from(process.env.RF_BROKER_STORAGE_KEY,'hex'),b.subarray(1,13));
d.setAuthTag(b.subarray(13,29));
const g=JSON.parse(Buffer.concat([d.update(b.subarray(29)),d.final()]));
if(!g.access_token||Date.now()/1000+300>=g.received_at+Number(g.expires_in))process.exit(2);
process.stdout.write(g.access_token);"""
    token=subprocess.run(["node","-e",code],input=rows[0]["cipher"],text=True,
        capture_output=True,check=True,timeout=5).stdout.strip()
    if not token:
        raise ValidationUnavailable("No usable access token")
    return token

class PriceHistoryOnly:
    def __init__(self, token, delay=2.0):
        self.token=token
        self.delay=delay
        self.last=0
        self.calls=0
        self.opener=build_opener(NoRedirect())
    def __call__(self,path,params):
        if path!="/marketdata/v1/pricehistory":
            raise ValidationUnavailable("Non-history endpoint blocked")
        if self.calls>=12:
            raise ValidationUnavailable("Validation API call budget exhausted")
        remaining=self.delay-(time.monotonic()-self.last)
        if remaining>0:time.sleep(remaining)
        self.calls+=1
        self.last=time.monotonic()
        request=Request("https://api.schwabapi.com"+path+"?"+urlencode(params),
            headers={"Authorization":"Bearer "+self.token,"Accept":"application/json"},method="GET")
        with self.opener.open(request,timeout=20) as response:
            return json.load(response)

def validate(get,symbols,now=None):
    report={"mode":"authenticated-marketdata-read-only","routingEligible":False,"symbols":{}}
    for symbol in symbols:
        if not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,14}",symbol):
            raise ValidationUnavailable("Invalid validation symbol")
        try:
            result=snapshot(get,symbol,int(time.time()) if now is None else now)
        except HTTPError as e:
            report["symbols"][symbol]={"error":"Schwab HTTP "+str(e.code)}
            if e.code in (401,403,429):break
            continue
        except (OSError,ValueError,ValidationUnavailable):
            report["symbols"][symbol]={"error":"Market data validation unavailable"}
            break
        frames={}
        for frame in ALL_FRAMES:
            r=result["frames"][frame]
            frames[frame]={k:r[k] for k in ("provider","sourceResolution","barCount",
                       "contiguousBarCount","time","expectedClose","fresh","status")}
            frames[frame]["score"]=r["grade"]["score"] if r["grade"] else None
        report["symbols"][symbol]={"frames":frames,"passed":all(
            r["provider"]=="Schwab" and r["status"]=="ready" and r["fresh"] and
            r["contiguousBarCount"]>=200 and isinstance(r["score"],(int,float)) and 0<=r["score"]<=100
            for r in frames.values())}
    report["allEightVerified"]=len(report["symbols"])==len(symbols) and all(
        r.get("passed") is True for r in report["symbols"].values())
    return report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("symbols",nargs="*",default=["MO","AAPL","SPY"])
    args=p.parse_args()
    if not 1<=len(args.symbols)<=4:
        p.error("Choose one to four mature-equity/ETF validation symbols")
    try:
        getter=PriceHistoryOnly(existing_access_token())
        result=validate(getter,args.symbols)
        result["marketDataGetRequests"]=getter.calls
        print(json.dumps(result,allow_nan=False))
        return 0 if result["allEightVerified"] else 2
    except (KeyError,ValueError,subprocess.SubprocessError,ValidationUnavailable,OSError):
        # Don't print exception details, token, database URL, ciphertext, or query.
        print(json.dumps({"allEightVerified":False,"error":"Secure authorization or validation unavailable",
                          "routingEligible":False}))
        return 2

if __name__=="__main__":
    raise SystemExit(main())

