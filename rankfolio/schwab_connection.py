"""Schwab personal account authorization and initial read-only synchronization."""
import broker_settings
import base64
import json
import os
import secrets
from http.cookies import SimpleCookie
from threading import Lock
from time import monotonic
from urllib.parse import parse_qs, urlencode
from urllib.request import Request, urlopen

CALLBACK = 'https://rankfolio.onrender.com/api/schwab/callback'
API = 'https://api.schwabapi.com'
pending = {}
lock = Lock()


def respond(handler, status, message, headers=()):
    body = message.encode()
    handler.send_response(status)
    for key, value in headers:
        handler.send_header(key, value)
    handler.send_header('Content-Type', 'text/plain; charset=utf-8')
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('Referrer-Policy', 'no-referrer')
    handler.send_header('Content-Length', str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def connect(handler):
    key = os.getenv('SCHWAB_CLIENT_ID')
    if not key or not os.getenv('SCHWAB_CLIENT_SECRET'):
        return respond(handler, 503, 'RankFolio is awaiting Schwab app credentials.')
    state = secrets.token_urlsafe(32)
    session = secrets.token_urlsafe(32)
    with lock:
        now = monotonic()
        for old in [s for s, (_, expiry) in pending.items() if expiry <= now]:
            del pending[old]
        if len(pending) >= 1000:
            return respond(handler, 429, 'Please retry later.')
        pending[state] = (session, now+600)
    query = urlencode(dict(client_id=key, redirect_uri=CALLBACK, response_type='code', state=state))
    respond(handler, 302, '', [('Location', API+'/v1/oauth/authorize?'+query),
        ('Set-Cookie', '__Host-rfs='+session+'; Path=/; Secure; HttpOnly; SameSite=None; Max-Age=600')])


def callback(handler):
    if handler.headers.get('Origin') != 'https://rankfolio.onrender.com':
        return respond(handler, 403, 'Start the connection from RankFolio.')
    try:
        size = int(handler.headers.get('Content-Length', 0))
        if not 0 < size <= 8192:
            raise ValueError()
        fields = parse_qs(handler.rfile.read(size).decode(), max_num_fields=2)
        state, code = fields['state'][0], fields['code'][0]
        cookies = SimpleCookie(handler.headers.get('Cookie',''))
        session = cookies['__Host-rfs'].value
        with lock:
            expected, expiry = pending.get(state, ('', 0))
            if expiry <= monotonic() or not secrets.compare_digest(session, expected):
                raise ValueError()
            del pending[state]
    except (KeyError, ValueError, TypeError):
        return respond(handler, 400, 'Connection session expired or invalid. Start again from RankFolio.')
    try:
        credentials = os.environ['SCHWAB_CLIENT_ID']+':'+os.environ['SCHWAB_CLIENT_SECRET']
        auth = base64.b64encode(credentials.encode()).decode()
        data = urlencode(dict(grant_type='authorization_code', code=code, redirect_uri=CALLBACK)).encode()
        with urlopen(Request(API+'/v1/oauth/token', data=data, headers={'Authorization':'Basic '+auth}), timeout=15) as res:
            tokens = json.load(res)
            token = tokens['access_token']
        with urlopen(Request(API+'/trader/v1/accounts?fields=positions', headers={'Authorization':'Bearer '+token}), timeout=15) as res:
            accounts = json.load(res)
        with urlopen(Request(API+'/trader/v1/accounts/accountNumbers', headers={'Authorization':'Bearer '+token}), timeout=15) as res:
            linked = json.load(res)
        if len(linked) != 1:
            return respond(handler, 409, 'Authorize one Schwab account to use its personal trading settings.')
        if not any(str(a['securitiesAccount']['accountNumber']) == str(linked[0]['accountNumber']) for a in accounts):
            raise ValueError('Account mismatch')
        owner = broker_settings.persist(tokens, linked[0])
    except Exception:
        return respond(handler, 502, 'Could not verify and save the Schwab connection. Start a new connection.')
    respond(handler, 303, '', [('Location', broker_settings.PATH), ('Set-Cookie', broker_settings.cookie(owner))])
