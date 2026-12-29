"""Isolated Render health server for a single read-only validation on startup.
Never starts RankFolio quotes, routing, notification or strategy workers.
"""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from validate_extended_universe import main

class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path=="/health":
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true,"mode":"validation-only"}')
        else:
            self.send_error(404)
    def log_message(self,*args):
        pass

def once():
    mode=os.environ.get("RF_VALIDATION_RUN")
    if mode not in ("2","3"):
        print("RF_VALIDATION_WAITING: secure configuration not activated",flush=True)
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
