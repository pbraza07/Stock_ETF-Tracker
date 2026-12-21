"""Notify the live router immediately after the signal ledger is published."""
import json
import os
import time
from pathlib import Path
from urllib.request import Request, urlopen

URL = 'https://rankfolio-quotes.onrender.com/api/scanner/published'


def fresh_rows(ledger, now):
    published = ledger.get('updatedAt')
    if type(published) is not int or not 0 <= now-published <= 900:
        return []
    return [row for row in ledger['rows']
            if row.get('publishedAt') == published and row.get('cohort') in ('live','v1-live')
            and not row.get('modeledReplay')]


def main():
    ledger = json.loads(Path('signal-data/entry-performance.json').read_text())
    rows = fresh_rows(ledger,int(time.time()))
    if not rows:
        print('No newly published live routing signals.')
        return
    identity = Request(os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']+'&audience=rankfolio-checkpoint',
                       headers={'Authorization':'Bearer '+os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']})
    with urlopen(identity,timeout=10) as response:
        token = json.load(response)['value']
    body = json.dumps({'performanceVersion':ledger['performanceVersion'],'rows':rows},allow_nan=False).encode()
    payload = Request(URL,data=body,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urlopen(payload,timeout=30) as response:
        print(f"Publication handoff staged {json.load(response)['staged']} new signals.")


if __name__=='__main__':
    main()
