"""Isolated member portal; no order, brokerage or trading-worker imports.

This service is a staging candidate, not the authorization boundary for the
legacy public RankFolio site. Do not replace that site's URL until migration.
"""
from layouts import (ADMIN_LAYOUTS, LAYOUT_COOKIE, THEMES, presentation, market_metrics, sector_heatmap, strategy_metrics)
import hashlib
import hmac
import html
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler

ADMIN = 'pbraza'
COOKIE = '__Host-rf_member'
USERNAME = re.compile(r'[a-z0-9][a-z0-9_.-]{2,31}\Z')
SESSION_TTL = 12 * 3600
LOGIN_WINDOW = 15 * 60
LOG_TTL = 90 * 86400
MAX_FORM = 8192
URLS = {
    'market': 'https://rankfolio.onrender.com/market.json',
    'performance': 'https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/refs/heads/rankfolio-signals/entry-performance.json',
}
LEGACY_ADMIN = 'https://rankfolio.onrender.com'  # staging-only navigation; not an auth gateway
MODES = (
    ('Market Leaders', 'Compares recent performance across sector peers to identify companies with sustained relative strength.'),
    ('Recession Resilience', 'Evaluates how companies have endured market stress, limited losses and recovered, while considering consistency and profitability.'),
    ('Profit Potential', 'Combines historical performance, projected upside, fundamentals, consistency and downside risk to assess potential opportunities.'),
)
CSS = """*{box-sizing:border-box}body{background:#edf4f3;color:#152c35;font:16px/1.5 system-ui;margin:0}
main{max-width:1050px;margin:0 auto;padding:24px}header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:28px}
.brand{font-weight:850;font-size:24px;letter-spacing:-1px}.brand b{color:#008a80}
nav{display:flex;gap:12px;flex-wrap:wrap;align-items:center}a{color:#076e69;text-decoration:none;font-weight:650}
h1{font-size:clamp(24px,4vw,34px);line-height:1.15;margin:0 0 20px}h2{font-size:20px}p{margin:8px 0 15px}
.panel{background:#fff;border:1px solid #d5e3e0;border-radius:15px;padding:22px;margin-bottom:18px;box-shadow:0 6px 20px #142e3510}
.login{max-width:420px;margin:8vh auto}label{display:block;font-weight:650;margin:12px 0 6px}
input,select,button{font:inherit;padding:11px 13px;border-radius:8px;border:1px solid #b9d1ce}input,select{width:100%;background:white}
button,.btn{background:#006d67;color:#fff;font-weight:700;border:0;cursor:pointer;display:inline-block;padding:11px 15px;border-radius:8px}
.subtle{background:#e7efed;color:#12413c}.login button{width:100%;margin-top:20px}small,.muted{color:#526f74}
.tabs{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px}.tabs a{background:#e5eeec;padding:10px;border-radius:8px}.tabs a[aria-current=page]{background:#006d67;color:white}
table{width:100%;border-collapse:collapse;font-size:14px;text-align:left}th,td{padding:10px;border-bottom:1px solid #e6efed;white-space:nowrap}
.scroll{overflow-x:auto}.good{color:#08704d}.bad{color:#ad2929}.notice{background:#fff4d9;padding:12px;border-radius:8px}.inline{display:inline}.inline button{margin:0}
form.admin{display:grid;gap:4px;max-width:450px}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.row input{width:auto;flex:1}
@media(max-width:600px){main{padding:16px}.panel{padding:16px}header{margin-bottom:18px}}
"""

def esc(v):
    return html.escape(str(v if v is not None else '—'), quote=True)

def username(value):
    name = str(value).strip().lower()
    if not USERNAME.fullmatch(name):
        raise ValueError('Use 3–32 letters, numbers, dots, underscores or hyphens.')
    return name

def password_bytes(value):
    if not isinstance(value, str) or len(value) < 6 or len(value) > 128:
        raise ValueError('Password must contain 6–128 characters.')
    return value.encode('utf-8')

def password_hash(value, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password_bytes(value), salt=salt, n=2**17, r=8, p=1,
                            dklen=32, maxmem=160*1024*1024)
    return salt.hex() + ':' + digest.hex()

def password_matches(value, encoded):
    try:
        salt, _ = encoded.split(':')
        return hmac.compare_digest(password_hash(value, bytes.fromhex(salt)), encoded)
    except (ValueError, TypeError):
        return False

def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()

def safe_ip(value):
    try:
        return ipaddress.ip_address(value.strip())
    except (ValueError, AttributeError):
        return None

def public_unicast(ip):
    return bool(ip and ip.is_global and not ip.is_multicast and not ip.is_reserved)

def client_ip(peer, forwarded, trusted):
    """Only walk XFF when the direct peer is in an operator-verified proxy CIDR."""
    ip = safe_ip(peer)
    if ip is None:
        return 'Unknown'
    if not any(ip in n for n in trusted):
        return str(ip) if public_unicast(ip) else 'Unknown'
    if not forwarded or len(forwarded) > 4096:
        return 'Unknown'
    chain = [safe_ip(x) for x in forwarded.split(',')]
    if any(x is None for x in chain):
        return 'Unknown'
    for hop in reversed(chain):
        if not any(hop in n for n in trusted):
            return str(hop) if public_unicast(hop) else 'Unknown'
    return 'Unknown'

PROBE_VALUES = {'8.8.8.8','1.1.1.1','9.9.9.9'}
def edge_headers(e):
    """Return parsed evidence; neither a caller header nor a proxy alone proves identity."""
    peer=safe_ip(e.get('REMOTE_ADDR',''))
    raw=e.get('HTTP_X_FORWARDED_FOR','')
    hops=[safe_ip(x) for x in raw.split(',')] if raw and len(raw)<=4096 else []
    if any(x is None for x in hops):hops=[]
    cf=safe_ip(e.get('HTTP_CF_CONNECTING_IP',''))
    return peer,hops,cf

def render_edge_ip(e):
    peer,hops,cf=edge_headers(e)
    # Explicit operator enablement is required after ingress spoof checks.
    # Reject direct/private peer access, uncorroborated or malformed sources.
    if not peer or not peer.is_loopback or not hops or not public_unicast(cf):
        return 'Unknown'
    if not e.get('HTTP_CF_RAY') or not e.get('HTTP_RNDR_ID') or hops[0]!=cf:
        return 'Unknown'
    return str(cf)

def ingress_probe(e):
    peer,hops,cf=edge_headers(e)
    first=hops[0] if hops else None;last=hops[-1] if hops else None
    # No addresses, raw headers, identities, cookies or request ids returned.
    return {'peerLoopback': bool(peer and peer.is_loopback),
            'xffCount': len(hops), 'firstPublic':public_unicast(first),
            'cfPublic':public_unicast(cf), 'firstMatchesCF':bool(first and cf and first==cf),
            'firstSentinel':str(first) in PROBE_VALUES,'lastSentinel':str(last) in PROBE_VALUES,
            'cfSentinel':str(cf) in PROBE_VALUES,'cfRayPresent':bool(e.get('HTTP_CF_RAY')),
            'renderRequestIdPresent':bool(e.get('HTTP_RNDR_ID')),
            'candidateUsable':render_edge_ip(e)!='Unknown'}

def region_for(ip, dbpath):
    address = safe_ip(ip)
    if not public_unicast(address) or not dbpath:
        return 'Unknown'
    try:
        import geoip2.database
        with geoip2.database.Reader(dbpath) as reader:
            location = reader.city(str(address))
            return ', '.join(x for x in (location.subdivisions.most_specific.name,
                                         location.country.name) if x) or 'Unknown'
    except Exception:
        return 'Unknown'

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  username TEXT PRIMARY KEY, password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('admin','reader')),
  active INTEGER NOT NULL CHECK(active IN (0,1)),
  created INTEGER NOT NULL, CHECK((username='pbraza')=(role='admin'))
);
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES users(username),
  csrf TEXT NOT NULL, expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS login_attempts(
  username TEXT NOT NULL, ip TEXT NOT NULL, at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS attempts_user ON login_attempts(username,at);
CREATE INDEX IF NOT EXISTS attempts_ip ON login_attempts(ip,at);
CREATE TABLE IF NOT EXISTS login_log(
  id INTEGER PRIMARY KEY, username TEXT NOT NULL, at INTEGER NOT NULL,
  ip TEXT NOT NULL, region TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS login_log_at ON login_log(at);
"""

class Store:
    integrity_errors = (sqlite3.IntegrityError,)

    def __init__(self, path, clock=time.time, hash_fn=password_hash, match_fn=password_matches):
        self.path, self.clock = path, clock
        self.hash_fn, self.match_fn = hash_fn, match_fn
        with self.db() as db:
            db.executescript(SCHEMA)
        self.dummy_hash = hash_fn(secrets.token_urlsafe(24))

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=10)
        try:
            c.row_factory = sqlite3.Row
            c.execute('PRAGMA foreign_keys=ON')
            with c:
                yield c
        finally:
            c.close()

    def begin_write(self, db):
        db.execute("BEGIN IMMEDIATE")

    def bootstrap(self, password=None):
        with self.db() as db:
            self.begin_write(db)
            if db.execute('SELECT 1 FROM users WHERE username=?',(ADMIN,)).fetchone():
                return False
            if password is None:
                raise RuntimeError('Set RF_ADMIN_BOOTSTRAP_PASSWORD via a secure secret before first launch.')
            db.execute('INSERT INTO users VALUES (?,?,?,?,?)',(ADMIN,self.hash_fn(password),'admin',1,int(self.clock())))
            return True

    def login(self, name, password, ip, region):
        try:
            name = username(name)
        except ValueError:
            name = 'invalid-user'
        now = int(self.clock())
        # Reserve an attempt before the expensive password KDF. Never trust an
        # unauthenticated username or IP as an authorization decision.
        with self.db() as db:
            self.begin_write(db)
            db.execute('DELETE FROM login_attempts WHERE at<?',(now-LOGIN_WINDOW,))
            db.execute('DELETE FROM sessions WHERE expires<=?',(now,))
            db.execute('DELETE FROM login_log WHERE at<?',(now-LOG_TTL,))
            if db.execute('SELECT count(*) AS n FROM login_attempts WHERE username=?',(name,)).fetchone()['n']>=6:
                return None
            if db.execute('SELECT count(*) AS n FROM login_attempts WHERE ip=?',(ip,)).fetchone()['n']>=25:
                return None
            db.execute('INSERT INTO login_attempts VALUES (?,?,?)',(name,ip,now))
            row=db.execute('SELECT * FROM users WHERE username=?',(name,)).fetchone()
        valid=self.match_fn(password,row['password_hash'] if row else self.dummy_hash)
        if not valid or not row or not row['active']:
            return None
        token,csrf=secrets.token_urlsafe(32),secrets.token_urlsafe(32)
        with self.db() as db:
            self.begin_write(db)
            latest=db.execute('SELECT * FROM users WHERE username=?',(name,)).fetchone()
            if not latest or not latest['active'] or not hmac.compare_digest(latest['password_hash'],row['password_hash']):
                return None
            db.execute('INSERT INTO sessions VALUES (?,?,?,?)',(token_hash(token),name,csrf,now+SESSION_TTL))
            db.execute('INSERT INTO login_log(username,at,ip,region) VALUES (?,?,?,?)',(name,now,ip,region))
            # Successful authentication clears this user's attempts from this IP only.
            db.execute('DELETE FROM login_attempts WHERE username=? AND ip=?',(name,ip))
        return token

    def session(self, token):
        if not token or not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):
            return None
        with self.db() as db:
            row=db.execute('SELECT u.username,u.role,s.csrf FROM sessions s JOIN users u ON u.username=s.username WHERE s.token_hash=? AND s.expires>? AND u.active=1',(token_hash(token),int(self.clock()))).fetchone()
        return dict(row) if row else None

    def logout(self, token):
        if token:
            with self.db() as db: db.execute('DELETE FROM sessions WHERE token_hash=?',(token_hash(token),))

    def _admin(self, db, actor):
        # Check role in database, not supplied form or client role.
        row=db.execute('SELECT 1 FROM users WHERE username=? AND role=\'admin\' AND active=1',(actor,)).fetchone()
        if not row: raise PermissionError('Administrator access required.')

    def create(self, actor, name, password):
        name=username(name); hashed=self.hash_fn(password)
        with self.db() as db:
            self.begin_write(db);self._admin(db,actor)
            try: db.execute('INSERT INTO users VALUES (?,?,?,?,?)',(name,hashed,'reader',1,int(self.clock())))
            except self.integrity_errors: raise ValueError('Username is already taken.')

    def change(self, actor, name, action, password=None):
        name=username(name)
        if name==ADMIN or action not in ('disable','enable','reset'):
            raise ValueError('This action is not available for the administrator.')
        with self.db() as db:
            self.begin_write(db);self._admin(db,actor)
            if action=='reset':
                db.execute('UPDATE users SET password_hash=? WHERE username=? AND role=\'reader\'',(self.hash_fn(password),name))
            else: db.execute('UPDATE users SET active=? WHERE username=? AND role=\'reader\'',(int(action=='enable'),name))
            db.execute('DELETE FROM sessions WHERE username=?',(name,))

    def rotate_admin_password(self, actor, token, current, replacement, confirmation, ip):
        # No role, permission, trading or account-name change. Existing session
        # and current password are both required. All old sessions are revoked.
        if actor != ADMIN or replacement != confirmation:
            raise ValueError('Password confirmation does not match.')
        password_bytes(replacement)
        if replacement == current:
            raise ValueError('Choose a different password.')
        now=int(self.clock())
        with self.db() as db:
            self.begin_write(db);self._admin(db,actor)
            active=db.execute('SELECT 1 FROM sessions WHERE token_hash=? AND username=? AND expires>?',(token_hash(token),actor,now)).fetchone()
            if not active:raise PermissionError('Sign in again.')
            db.execute('DELETE FROM login_attempts WHERE at<?',(now-LOGIN_WINDOW,))
            if db.execute('SELECT count(*) AS n FROM login_attempts WHERE username=?',(actor,)).fetchone()['n']>=6:
                raise ValueError('Too many attempts. Wait before trying again.')
            db.execute('INSERT INTO login_attempts VALUES (?,?,?)',(actor,ip,now))
            row=db.execute('SELECT password_hash FROM users WHERE username=?',(actor,)).fetchone()
        if not row or not self.match_fn(current,row['password_hash']):
            raise ValueError('Current password is incorrect.')
        new_hash=self.hash_fn(replacement)
        with self.db() as db:
            self.begin_write(db);self._admin(db,actor)
            latest=db.execute('SELECT password_hash FROM users WHERE username=?',(actor,)).fetchone()
            active=db.execute('SELECT 1 FROM sessions WHERE token_hash=? AND username=? AND expires>?',(token_hash(token),actor,int(self.clock()))).fetchone()
            if not active or not latest or not hmac.compare_digest(latest['password_hash'],row['password_hash']):
                raise PermissionError('Sign in again.')
            db.execute('UPDATE users SET password_hash=? WHERE username=? AND role=\'admin\'',(new_hash,actor))
            db.execute('DELETE FROM sessions WHERE username=?',(actor,))
            db.execute('DELETE FROM login_attempts WHERE username=? AND ip=?',(actor,ip))

    def admin_data(self, actor):
        with self.db() as db:
            self._admin(db,actor)
            users=db.execute('SELECT username,role,active,created FROM users ORDER BY role,username').fetchall()
            logs=db.execute('SELECT username,at,ip,region FROM login_log WHERE at>=? ORDER BY at DESC,id DESC LIMIT 300',(int(self.clock())-LOG_TTL,)).fetchall()
        return users,logs

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

PRIVATE_URLS = {
    'market': 'https://api.github.com/repos/pbraza07/rankfolio-private-publications/contents/market.json?ref=main',
    'performance': 'https://api.github.com/repos/pbraza07/rankfolio-private-publications/contents/entry-performance.json?ref=main',
}

class PublishedData:
    def __init__(self, clock=time.time, private_required=None, read_token=None, opener=None):
        self.clock=clock;self.cache={}
        self.private_required=(os.environ.get('RF_PRIVATE_FEEDS_REQUIRED')=='1' if private_required is None else private_required)
        self.read_token=os.environ.get('RF_GITHUB_READ_TOKEN','') if read_token is None else read_token
        self.opener=opener or build_opener(NoRedirect())
    def get(self,key):
        if key not in URLS:raise ValueError('Unrecognized snapshot')
        # Private mode must not fall back to a public URL if auth fails.
        private=self.private_required or bool(self.read_token)
        if private and not self.read_token:raise ValueError('Private data access is not configured')
        now=self.clock();old=self.cache.get((private,key))
        if old and now-old[0]<60:return old[1]
        headers={'User-Agent':'RankFolio member portal'}
        if private:
            headers.update({'Authorization':'Bearer '+self.read_token,'Accept':'application/vnd.github.raw+json','X-GitHub-Api-Version':'2022-11-28'})
        with self.opener.open(Request((PRIVATE_URLS if private else URLS)[key],headers=headers),timeout=8) as response:
            raw=response.read(5*1024*1024+1)
            if len(raw)>5*1024*1024:raise ValueError('Snapshot too large')
            data=json.loads(raw)
        self.cache[(private,key)]=(now,data)
        return data

def number(v):
    return v if type(v) in (int,float) and -1e15<v<1e15 else None
def fmt(v, suffix=''):
    n=number(v)
    return f'{n:,.2f}{suffix}' if n is not None else '—'
def stamp(v):
    try:return datetime.fromtimestamp(int(v),timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    except (ValueError,TypeError,OverflowError,OSError):return '—'

def market_projection(raw, mode):
    """Allowlist only display fields. Do not send provider names, ranking
    drivers, proprietary weights, strategy checks or raw snapshot to browsers."""
    groups=raw.get('groups',[]);stocks=raw.get('stocks',{})
    rows=[]
    for item in groups[mode] if len(groups)>mode else []:
        if not isinstance(item,dict):continue
        sym=item.get('symbol'); stock=stocks.get(sym,{})
        if not isinstance(sym,str) or not re.fullmatch(r'[A-Z0-9.-]{1,15}',sym) or not isinstance(stock,dict):continue
        rows.append(dict(symbol=sym,name=str(stock.get('name') or sym)[:150],
                         sector=str(item.get('sector') or stock.get('sector') or '')[:80],
                         rank=number(item.get('rank')),price=number(stock.get('price')),
                         change=number(stock.get('change'))))
    return rows

def performance_projection(raw):
    # This published ledger is modeled; it is not brokerage fill evidence.
    rows=[]
    for row in raw.get('rows',[]):
        if not isinstance(row,dict) or row.get('status')!='open':continue
        strategy=row.get('strategyVersion');sym=row.get('symbol')
        if not isinstance(sym,str) or not re.fullmatch(r'[A-Z0-9.-]{1,15}',sym):continue
        strategy = 'V4.1' if strategy == 'V41' else strategy if strategy in ('V1','V2','V3','V4','V4.1') else 'Legacy / unclassified'
        rows.append(dict(symbol=sym,strategy=strategy,entry=number(row.get('entryPrice')),
                         mark=number(row.get('markPrice')),pnl=number(row.get('netReturn')),
                         entryAt=number(row.get('entryAt')),markAt=number(row.get('markAt'))))
    return rows

def form_token(session):
    return '<input type="hidden" name="csrf" value="'+esc(session['csrf'])+'">'

def page(body, session=None, section=''):
    nav=''; controls=''
    layout=presentation(session['role'],session.get('layout'),section) if session else 'member'
    if session:
        nav='<nav><a href="/">Top stocks</a><a href="/scorecard">Scorecard</a><a href="/settings">Settings</a>'
        if session['role']=='admin':
            nav+='<a href="/admin">User accounts</a>'
            pref=session.get('layout','institutional')
            destination={'scorecard':'/scorecard','settings':'/settings','admin':'/admin'}.get(section,'/')
            controls='<div class="layout-controls"><form method="post" action="/admin/layout">'+form_token(session)+'<input type="hidden" name="return" value="'+destination+'">'
            for val,label in (('institutional','Institutional Pro'),('heatmap','Market Heatmap'),('original','Original layout')):
                controls+='<button class="subtle" name="layout" value="'+val+'" aria-pressed="'+str(val==pref).lower()+'">'+label+'</button>'
            controls+='</form><a class="legacy-link" href="'+LEGACY_ADMIN+'">Open original RankFolio workspace</a></div>'
        nav+='<form method="post" action="/logout" class="inline">'+form_token(session)+'<button class="subtle">Sign out</button></form></nav>'
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>RankFolio</title><style>'+CSS+THEMES+'</style></head><body data-layout="'+layout+'"><main><header><span class="brand"><b>▥</b> RankFolio</span>'+nav+'</header>'+controls+body+'</main></body></html>')

def table(headers, rows):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th scope="col">'+esc(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'

class App:
    def __init__(self, store, origin, data=None, trusted=(), geo_db=None, actual=None, edge_verified=False, probe_enabled=False):
        if not origin.startswith('https://') or origin.endswith('/'):
            raise ValueError('Configure exact HTTPS portal origin without trailing slash.')
        self.store=store;self.origin=origin;self.data=data or PublishedData()
        self.trusted=tuple(ipaddress.ip_network(x) for x in trusted)
        self.geo_db=geo_db
        self.edge_verified=edge_verified
        self.probe_enabled=probe_enabled
        self.actual=actual

    def resolve_ip(self,e):
        if self.edge_verified:
            result=render_edge_ip(e)
            if result!='Unknown':return result
        return client_ip(e.get('REMOTE_ADDR',''),e.get('HTTP_X_FORWARDED_FOR',''),self.trusted)

    def __call__(self, e, start):
        path=e.get('PATH_INFO','');method=e.get('REQUEST_METHOD','')
        cookie=SimpleCookie()
        try:cookie.load(e.get('HTTP_COOKIE',''))
        except Exception:pass
        token=cookie[COOKIE].value if COOKIE in cookie else ''
        session=self.store.session(token)
        if session and session['role']=='admin':
            pref=cookie[LAYOUT_COOKIE].value if LAYOUT_COOKIE in cookie else 'institutional'
            session=dict(session,layout=pref if pref in ADMIN_LAYOUTS else 'institutional')
        headers=[('Cache-Control','no-store'),('X-Content-Type-Options','nosniff'),
                 # Same-origin HTML form POSTs need the real Origin header.
                 # no-referrer produces Origin: null in navigation-mode browsers.
                 ('Referrer-Policy','same-origin'),('X-Frame-Options','DENY'),
                 ('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"),
                 ('Strict-Transport-Security','max-age=31536000')]
        def reply(status,body='',extra=()):
            start(status,headers+[('Content-Type','text/html; charset=utf-8')]+list(extra))
            return [body.encode()]
        def redirect(path,extra=()):return reply('303 See Other','',[('Location',path),*extra])
        def fail(status,msg):return reply(status,page('<div class="panel"><h1>'+esc(msg)+'</h1></div>',session))
        def login_form(error=''):
            return page('<section class="panel login"><h1>Sign in</h1>'+('<p class="notice">'+esc(error)+'</p>' if error else '')+
                '<form method="post" action="/login"><label for="name">Username</label><input id="name" name="username" autocomplete="username" required maxlength="32"><label for="pw">Password</label><input id="pw" name="password" type="password" autocomplete="current-password" required minlength="6" maxlength="128"><button>Sign in</button></form><p class="muted">Access is managed by your administrator.</p></section>')
        if path=='/health' and method=='GET':
            if self.probe_enabled and e.get('HTTP_X_RF_INGRESS_PROBE')=='rankfolio-diagnostic-v1':
                result=ingress_probe(e);result['geoDbReady']=bool(self.geo_db and os.path.isfile(self.geo_db));result['edgeEnabled']=self.edge_verified
                start('200 OK',headers+[('Content-Type','application/json')]);return [json.dumps(result).encode()]
            return reply('200 OK','ok')
        if method not in ('GET','POST'):return fail('405 Method Not Allowed','Method not allowed')
        if method=='POST':
            if e.get('HTTP_ORIGIN')!=self.origin:
                return reply('403 Forbidden',page('<div class="panel"><h1>Request origin rejected</h1><p>Open a fresh RankFolio page before submitting again.</p><p><a href="/login">Return to sign in</a></p></div>',session))
            if e.get('CONTENT_TYPE','').split(';')[0]!='application/x-www-form-urlencoded':return fail('415 Unsupported Media Type','Invalid form')
            try:
                n=int(e.get('CONTENT_LENGTH') or 0)
                if not 0<n<=MAX_FORM:raise ValueError()
                fields=parse_qs(e['wsgi.input'].read(n).decode(),max_num_fields=8,keep_blank_values=True)
                if any(len(v)!=1 for v in fields.values()):raise ValueError()
                f={k:v[0] for k,v in fields.items()}
            except (ValueError,UnicodeError,KeyError):return fail('400 Bad Request','Invalid form')
            if path=='/login':
                ip=self.resolve_ip(e)
                new=self.store.login(f.get('username',''),f.get('password',''),ip,region_for(ip,self.geo_db))
                if not new:return reply('401 Unauthorized',login_form('Sign in failed. Check your details or wait before trying again.'))
                return redirect('/',[('Set-Cookie',f'{COOKIE}={new}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={SESSION_TTL}')])
            if not session:return fail('401 Unauthorized','Sign in required')
            if not hmac.compare_digest(f.get('csrf',''),session['csrf']):return fail('403 Forbidden','Reload the page and try again')
            if path=='/logout':
                self.store.logout(token)
                return redirect('/login',[('Set-Cookie',f'{COOKIE}=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0')])
            if session['role']!='admin':return fail('403 Forbidden','Read-only account')
            if path=='/admin/password':
                try:
                    ip=self.resolve_ip(e)
                    self.store.rotate_admin_password(session['username'],token,f.get('current',''),f.get('replacement',''),f.get('confirm',''),ip)
                except (ValueError,PermissionError) as exc:
                    return fail('400 Bad Request',str(exc))
                return redirect('/login',[('Set-Cookie',f'{COOKIE}=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0')])
            if path=='/admin/layout':
                choice=f.get('layout')
                destination=f.get('return','/')
                if choice not in ADMIN_LAYOUTS or destination not in ('/','/scorecard','/settings','/admin'):
                    return fail('400 Bad Request','Invalid layout selection')
                return redirect(destination,[('Set-Cookie',f'{LAYOUT_COOKIE}={choice}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=31536000')])
            try:
                if path=='/admin/create':self.store.create(session['username'],f.get('username',''),f.get('password',''))
                elif path=='/admin/change':self.store.change(session['username'],f.get('username',''),f.get('action',''),f.get('password'))
                else:return fail('404 Not Found','Page not found')
            except (ValueError,PermissionError) as exc:return fail('400 Bad Request',str(exc))
            return redirect('/admin')
        if path=='/login':return redirect('/') if session else reply('200 OK',login_form())
        if not session:return redirect('/login')
        if path=='/':
            query=parse_qs(e.get('QUERY_STRING','')); mode=query.get('mode',['0'])[0]
            mode=int(mode) if mode in ('0','1','2') else 0
            tabs='<div class="tabs">'+''.join('<a href="/?mode='+str(i)+'"'+(' aria-current="page"' if i==mode else '')+'>'+esc(item[0])+'</a>' for i,item in enumerate(MODES))+'</div>'
            body='<h1>Top stocks</h1>'+tabs+'<section class="panel"><details><summary>How stocks are ranked</summary><p>'+esc(MODES[mode][1])+'</p></details></section>'
            try:
                raw=self.data.get('market');rows=market_projection(raw,mode)
                search=query.get('search',[''])[0][:80]
                sector=query.get('sector',[''])[0][:80]
                layout=presentation(session['role'],session.get('layout'),'market')
                if layout=='institutional':body+=market_metrics(rows)
                if layout=='heatmap':body+=sector_heatmap(rows,mode,sector,search)
                sectors=sorted({r['sector'] for r in rows if r['sector']})
                body+='<section class="panel"><form class="row" method="get" action="/"><input type="hidden" name="mode" value="'+str(mode)+'"><input name="search" aria-label="Search stocks" placeholder="Search stocks" value="'+esc(search)+'"><select name="sector" aria-label="Sector"><option value="">All sectors</option>'+''.join('<option'+(' selected' if v==sector else '')+'>'+esc(v)+'</option>' for v in sectors)+'</select><button>Filter</button></form>'
                rows=[r for r in rows if (not sector or r['sector']==sector) and (not search or search.casefold() in (r['symbol']+' '+r['name']).casefold())]
                body+='<p class="muted">'+str(len(rows))+' stocks · Published market snapshot</p>'+table(['Rank','Symbol','Company','Sector','Price','Day'],[[r['rank'],r['symbol'],r['name'],r['sector'],fmt(r['price']),fmt(r['change'],'%')] for r in rows])+'</section>'
            except (OSError,ValueError,TypeError,KeyError,AttributeError):body+='<p class="notice">Rankings are temporarily unavailable.</p>'
            return reply('200 OK',page(body,session,'market'))
        if path=='/scorecard':
            body='<h1>Current order performance</h1>'
            if self.actual:
                body+='<section class="panel"><h2>Actual tracked orders</h2><p class="muted">Recorded broker fills, matched to tracked orders. Not a complete brokerage-position reconciliation. Returns are estimated before costs; unavailable for stale marks or missing entry costs.</p>'
                try:
                    actual=self.actual()
                    if presentation(session['role'],session.get('layout'),'scorecard')=='strategy':body+=strategy_metrics(actual,'Actual tracked orders by strategy')
                    body+=table(['Symbol','Strategy','Entry','Last mark','Est. return','Mark time','Mark status'],[[r['symbol'],r['strategy'],fmt(r['entry']),fmt(r['mark']),fmt(r['pnl'],'%'),stamp(r['markAt']),r['markStatus']] for r in actual])
                    if not actual:body+='<p>No eligible tracked orders are available.</p>'
                except Exception:body+='<p class="notice">Tracked-order performance is temporarily unavailable.</p>'
                body+='</section>'
            body+='<section class="panel"><h2>Modeled scorecard</h2><p class="muted">Published modeled orders. These results do not confirm actual brokerage fills.</p>' 
            try:
                raw=self.data.get('performance'); rows=performance_projection(raw)
                if presentation(session['role'],session.get('layout'),'scorecard')=='strategy':body+=strategy_metrics(rows,'Modeled open orders by strategy')
                body+='<p class="muted">Updated '+esc(stamp(raw.get('updatedAt')))+'</p>'+table(['Symbol','Strategy','Entry','Mark','Net return','Entry time','Mark time'],[[r['symbol'],r['strategy'],fmt(r['entry']),fmt(r['mark']),fmt(r['pnl'],'%'),stamp(r['entryAt']),stamp(r['markAt'])] for r in rows])
                if not rows:body+='<p>No published open modeled orders.</p>'
            except (OSError,ValueError,TypeError,KeyError,AttributeError):body+='<p class="notice">Scorecard is temporarily unavailable.</p>'
            return reply('200 OK',page(body+'</section>',session,'scorecard'))
        if path=='/settings':
            body='<h1>Settings</h1><section class="panel"><h2>Account</h2><p>'+esc(session['username'])+' · '+('Administrator' if session['role']=='admin' else 'Read only')+'</p>'
            if session['role']=='admin':
                body+='<p><a class="btn" href="/admin">Manage user accounts</a></p><p><a href="'+LEGACY_ADMIN+'">Open existing administrator workspace</a></p>'
                body+='<section class="panel"><h2>Change administrator password</h2><p>Changing it signs out every existing RankFolio member session for this administrator.</p><form class="admin" method="post" action="/admin/password">'+form_token(session)+'<label>Current password<input type="password" name="current" autocomplete="current-password" minlength="6" maxlength="128" required></label><label>New password<input type="password" name="replacement" autocomplete="new-password" minlength="6" maxlength="128" required></label><label>Confirm new password<input type="password" name="confirm" autocomplete="new-password" minlength="6" maxlength="128" required></label><button>Change password</button></form></section>'
            return reply('200 OK',page(body+'</section>',session,'settings'))
        if path=='/admin':
            if session['role']!='admin':return fail('403 Forbidden','Administrator access required')
            users,logs=self.store.admin_data(session['username']);csrf=form_token(session)
            body='<h1>User accounts</h1><section class="panel"><h2>Create read-only account</h2><form class="admin" method="post" action="/admin/create">'+csrf+'<label>Username<input name="username" required maxlength="32" autocomplete="off"></label><label>Password<input name="password" type="password" minlength="6" maxlength="128" autocomplete="new-password" required></label><small>Minimum 6 characters. A longer unique password is recommended.</small><button>Create account</button></form></section><section class="panel"><h2>Accounts</h2>'
            for u in users:
                body+='<p>'+esc(u['username'])+' · '+esc(u['role'])+' · '+('Active' if u['active'] else 'Disabled')+'</p>'
                if u['role']=='reader':
                    name=esc(u['username']);action='disable' if u['active'] else 'enable'
                    body+='<form class="inline" method="post" action="/admin/change">'+csrf+'<input type="hidden" name="username" value="'+name+'"><button class="subtle" name="action" value="'+action+'">'+action.title()+'</button></form><form class="row" method="post" action="/admin/change">'+csrf+'<input type="hidden" name="username" value="'+name+'"><input type="password" name="password" required minlength="6" maxlength="128" autocomplete="new-password" placeholder="New password" aria-label="New password for '+name+'"><button name="action" value="reset">Reset password</button></form>'
            body+='</section><section class="panel"><h2>Login activity</h2><p class="muted">Successful sign-ins. IP regions are approximate; unknown if not verified. Retention: 90 days.</p>'+table(['Username','Time (UTC)','IP address','Region'],[[r['username'],stamp(r['at']),r['ip'],r['region']] for r in logs])+'<p class="muted">Proxy trust: '+('Verified Render edge mode' if self.edge_verified else 'Configured; requires verified ingress' if self.trusted else 'Not configured; internal proxy addresses are not visitor IPs')+'. Region database: '+('Ready' if self.geo_db and os.path.isfile(self.geo_db) else 'Configured; not ready' if self.geo_db else 'Not configured')+'.</p>'+('<p class="muted"><a href="https://db-ip.com">IP Geolocation by DB-IP</a></p>' if self.geo_db and 'rankfolio-dbip-city-lite' in self.geo_db else '')+'</section>'
            return reply('200 OK',page(body,session,'admin'))
        return fail('404 Not Found','Page not found')

def create_app():
    path=os.environ['RF_MEMBER_DB_PATH'];store=Store(path)
    store.bootstrap(os.environ.get('RF_ADMIN_BOOTSTRAP_PASSWORD'))
    return App(store,os.environ['RF_MEMBER_ORIGIN'],
               trusted=[x.strip() for x in os.environ.get('RF_TRUSTED_PROXY_CIDRS','').split(',') if x.strip()],
               geo_db=os.environ.get('RF_GEOIP_DB'))
