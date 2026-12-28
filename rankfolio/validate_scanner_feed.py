"""Read-only validation. Never invokes scan_market.main, routing, ledger, or notifications."""
import argparse
import json
import time
from schwab_scanner_inputs import fetch, build

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('symbols',nargs='*',default=['MO','AAPL','SPY'])
    args=parser.parse_args()
    ready=0
    for symbol in args.symbols:
        payload=fetch(symbol)
        result=build(symbol,payload,int(time.time()))
        if any(result['frames'][f]['status']!='ready' for f in ('30M','1H','4H')):
            payload['wide']=fetch(symbol,'wide')['wide']
            result=build(symbol,payload,int(time.time()))
        print(json.dumps({'symbol':symbol,'provider':'Schwab','ready':result['ready'],
                          'frames':result['frames'],'routingEligible':False}),flush=True)
        ready+=int(result['ready'])
    print(json.dumps({'fullyReady':ready,'symbols':len(args.symbols),'routingEligible':False}),flush=True)
    return 0 if ready==len(args.symbols) else 1

if __name__=='__main__':raise SystemExit(main())
