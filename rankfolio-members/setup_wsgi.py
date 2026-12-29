"""Fail-closed deployment entry point. Setup mode exposes no member data."""
import os
from member_portal import App, esc, page


class SetupLocked:
    def __call__(self,e,start):
        path=e.get('PATH_INFO','');method=e.get('REQUEST_METHOD','')
        headers=[('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),
                 ('X-Content-Type-Options','nosniff'),('X-Frame-Options','DENY'),
                 ('Referrer-Policy','no-referrer'),
                 ('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")]
        if path=='/health' and method=='GET':
            start('200 OK',headers)
            return [b'{"service":"alive","mode":"setup-locked","memberReady":false}']
        start('503 Service Unavailable',headers)
        return [page('<section class="panel login"><h1>RankFolio member access</h1><p>Secure account setup is not complete. Member access is currently unavailable.</p></section>').encode()]

class ReadyApp:
    def __init__(self,app):self.app=app
    def __call__(self,e,start):
        if e.get('PATH_INFO')=='/ready' and e.get('REQUEST_METHOD')=='GET':
            ready=False
            try:
                with self.app.store.db() as db:
                    row=db.execute("SELECT 1 FROM users WHERE username='pbraza' AND role='admin' AND active=1").fetchone()
                    db.execute('SELECT symbol FROM member_open_orders LIMIT 0')
                    ready=bool(row)
            except Exception:pass
            start('200 OK' if ready else '503 Service Unavailable',[('Content-Type','application/json'),('Cache-Control','no-store')])
            return [b'{"memberReady":true}' if ready else b'{"memberReady":false}']
        return self.app(e,start)

def create_app():
    if not os.environ.get('RF_MEMBER_DATABASE_URL'):
        # Do not connect to any database or fetch market data when locked.
        return SetupLocked()
    from postgres_store import create_app as configured_app
    return ReadyApp(configured_app())
