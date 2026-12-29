"""Isolated Render health server for a single read-only validation on startup.
Never starts RankFolio quotes, routing, notification or strategy workers.
"""
import json
import os
import threading
import unittest
from collections import Counter
from progressive_schwab import evidence
PROGRESSIVE = {'status':'pending','routingEligible':False}
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from validate_extended_universe import main

class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path=="/health":
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true,"mode":"validation-only"}')
        elif self.path=="/progressive-validation":
            self.send_response(200 if PROGRESSIVE['status']=='passed' else 503)
            self.send_header("Content-Type","application/json")
            self.end_headers()
            self.wfile.write(json.dumps(PROGRESSIVE).encode())
        else:
            self.send_error(404)
    def log_message(self,*args):
        pass

def once():
    mode=os.environ.get("RF_VALIDATION_RUN")
    if mode not in ("2","3"):
        # Only synthetic data and the pinned historical report; no grant/DB access.
        global PROGRESSIVE
        suite=unittest.defaultTestLoader.loadTestsFromNames(['test_progressive_schwab.ProgressiveTests', 'test_scanner_progressive_bridge.BridgeTests', 'test_progressive_history_cache.CacheTests'])
        result=unittest.TextTestRunner(verbosity=1).run(suite)
        history,_=evidence()
        counts=Counter(f for frames in history.values() for f,v in frames.items() if v)
        PROGRESSIVE=dict(status='passed' if result.wasSuccessful() else 'failed',
                         tests=result.testsRun,universe=len(history),historicalCoverage=dict(counts),
                         routingEligible=False,authenticatedLiveRefresh=False)
        print('RF_PROGRESSIVE_VALIDATION '+json.dumps(PROGRESSIVE),flush=True)
        return
    try:
        if mode=="3":
            from validate_coverage_probe import main as probe
            status=probe()
        else:
            status=main()
        print("RF_VALIDATION_FINISHED:"+str(status),flush=True)
    except Exception:
        print("RF_VALIDATION_FINISHED:2",flush=True)

if __name__=="__main__":
    threading.Thread(target=once,daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0",int(os.environ.get("PORT","10000"))),Health).serve_forever()

