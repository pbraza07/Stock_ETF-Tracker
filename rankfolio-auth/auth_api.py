"""RankFolio authentication boundary. No imports of trading or quote workers."""
import hashlib, hmac, ipaddress, json, os, re, secrets, time, threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.error import URLError

ORIGIN = "https://rankfolio.onrender.com"
ROOT = "https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/"
USER = re.compile(r"[a-z0-9][a-z0-9_.-]{2,31}\Z")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
SYMBOL_FILE = re.compile(r"(?:charts|funds)/[A-Za-z0-9.-]{1,24}\.json\Z")
FILES = frozenset(("market.json","changes-0.json","changes-1.json","changes-2.json","etf-catalog.json",
                   "data-updates.json","sector-performance.json","history-refresh.json","market-sessions.json",
                   "legacy-losses.json","v4-forward.json","v4.json"))
SIGNALS = {"scorecards.json":("rankfolio-signals","scorecards.json"),
           "adaptive.json":("rankfolio-adaptive","adaptive.json"),
           "trend.json":("rankfolio-trend","trend.json"),
           "independent.json":("rankfolio-independent","independent.json"),
           "entry-performance.json":("rankfolio-signals","entry-performance.json"),
           "recent.json":("rankfolio-signals","recent.json"),"status.json":("rankfolio-signals","status.json")}
ITERATIONS=600_000
LIMIT=8
WINDOW=900
LIFETIME=8*3600
MAX_BYTES=16*1024*1024
CACHE, LOCK = {}, threading.Lock()
GEO_DB=None
LOGIN_LOCK = threading.Lock()
DUMMY = "pbkdf2_sha256$600000$" + "0"*32 + "$" + "0"*64

def password_hash(password):
    if not isinstance(password,str) or not 6 <= len(password) <= 128:
        raise ValueError("Password must contain 6–128 characters")
    salt=secrets.token_hex(16)
    digest=hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),ITERATIONS).hex()
    return f"pbkdf2_sha256${ITERATIONS}${salt}${digest}"

def check_password(password, stored):
    if not isinstance(password,str) or len(password)>128: return False
    # Existing administrator uses the previously deployed scrypt format.
    if isinstance(stored,str) and re.fullmatch(r"[0-9a-f]{32}:[0-9a-f]{64}",stored):
        salt,digest=stored.split(":")
        calculated=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**17,r=8,p=1,dklen=32,maxmem=160*1024*1024).hex()
        return hmac.compare_digest(calculated,digest)
    try:
        alg, rounds, salt, digest = stored.split("$")
        if alg!="pbkdf2_sha256" or int(rounds)!=ITERATIONS or len(salt)!=32 or len(digest)!=64: raise ValueError()
        actual=hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),ITERATIONS).hex()
        return hmac.compare_digest(actual,digest)
    except (ValueError,TypeError):
        hashlib.pbkdf2_hmac("sha256",password.encode(),bytes(16),ITERATIONS)
        return False

def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()

def upstream(path):
    if path in FILES or SYMBOL_FILE.fullmatch(path): return ROOT+"rankfolio-static-release/rankfolio-dist/"+path
    if path in SIGNALS:
        branch, file = SIGNALS[path]
        return ROOT+branch+"/"+file
    if re.fullmatch(r"signals/[A-Z0-9.-]{1,15}\.json",path): return ROOT+"rankfolio-signals/"+path.removeprefix("signals/")
    raise ValueError("Unknown snapshot")

def safe_ip(value):
    try: return ipaddress.ip_address(value.strip())
    except (ValueError,AttributeError): return None

def ingress(headers,peer):
    peer=safe_ip(peer)
    raw=headers.get("X-Forwarded-For","")
    hops=[safe_ip(x) for x in raw.split(",")] if raw and len(raw)<=4096 else []
    cf=safe_ip(headers.get("CF-Connecting-IP",""))
    good=bool(peer and peer.is_loopback and hops and all(hops) and cf and cf.is_global
              and not cf.is_multicast and not cf.is_reserved and hops[0]==cf
              and headers.get("CF-Ray") and headers.get("Rndr-Id"))
    return good, cf

def client_ip(headers,peer):
    good,cf=ingress(headers,peer)
    if os.getenv("RF_RENDER_EDGE_VERIFIED")=="1" and good: return str(cf)
    # Unverified proxy headers must not be treated as audit evidence.
    address=safe_ip(peer)
    if address and address.is_global and not address.is_multicast and not address.is_reserved:
        return str(address)
    return "Unknown"

def region_for(ip):
    # No outbound IP lookup or external disclosure. Optional locally installed
    # GeoIP database; if unavailable, record unknown rather than fabricate.
    path=GEO_DB or os.getenv("RF_GEOIP_DB")
    if not path: return "Unavailable"
    try:
        import geoip2.database
        with geoip2.database.Reader(path) as reader:
            item=reader.city(ip)
            return ", ".join(x for x in (item.city.name,item.subdivisions.most_specific.name,item.country.name) if x) or "Unavailable"
    except Exception: return "Unavailable"

def connect():
    import psycopg
    from psycopg.rows import dict_row
    dsn=os.environ["RF_AUTH_DATABASE_URL"]
    conn=psycopg.connect(dsn, connect_timeout=5, row_factory=dict_row, sslmode="require",
                         options="-c statement_timeout=5000 -c lock_timeout=2000")
    with conn.cursor() as c:
        c.execute("SELECT current_user AS role")
        if c.fetchone()["role"]!="rankfolio_members_login":
            conn.close()
            raise RuntimeError("Refusing non-isolated database account")
    return conn

def initialize():
    if not os.getenv("RF_AUTH_DATABASE_URL"): return
    # A one-time reset for the pre-existing legacy administrator hash only.
    # Secret must be supplied through Render, never GitHub or logs.
    initial=os.getenv("RF_ADMIN_INITIAL_PASSWORD")
    if not initial: return
    with connect() as c:
        row=c.execute("SELECT password_hash,role FROM rankfolio_members.users WHERE username='pbraza' FOR UPDATE").fetchone()
        if not row or row["role"]!="admin": raise RuntimeError("Existing admin record missing")
        if not row["password_hash"].startswith("pbkdf2_sha256$"):
            c.execute("UPDATE rankfolio_members.users SET password_hash=%s WHERE username='pbraza'",(password_hash(initial),))
            c.execute("DELETE FROM rankfolio_members.sessions WHERE username='pbraza'")

def json_ready(value):
    if isinstance(value,Decimal): return float(value)
    raise TypeError()

class Handler(BaseHTTPRequestHandler):
    server_version="RankFolioAuth"
    sys_version=""
    def log_message(self,*args): pass
    def send(self,status,payload):
        body=json.dumps(payload,default=json_ready,separators=(",",":"),allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","no-store, private")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'")
        if self.headers.get("Origin")==ORIGIN:
            self.send_header("Access-Control-Allow-Origin",ORIGIN)
            self.send_header("Vary","Origin")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        if self.command!="HEAD": self.wfile.write(body)
    def do_OPTIONS(self):
        if self.headers.get("Origin")!=ORIGIN: return self.send(403,{"error":"Origin rejected"})
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin",ORIGIN)
        self.send_header("Vary","Origin")
        self.send_header("Access-Control-Allow-Headers","Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods","GET, POST, OPTIONS")
        self.send_header("Access-Control-Max-Age","300")
        self.end_headers()
    def do_GET(self): self.handle_route("GET")
    def do_POST(self): self.handle_route("POST")
    def do_PUT(self): self.send(405,{"error":"Method not allowed"})
    def do_PATCH(self): self.send(405,{"error":"Method not allowed"})
    def do_DELETE(self): self.send(405,{"error":"Method not allowed"})
    def body(self):
        try: n=int(self.headers.get("Content-Length","0"))
        except ValueError: raise ValueError("Invalid request")
        if not 1<=n<=4096 or self.headers.get("Content-Type","").split(";")[0]!="application/json": raise ValueError("Invalid request")
        x=json.loads(self.rfile.read(n))
        if not isinstance(x,dict): raise ValueError("Invalid request")
        return x
    def session(self,c):
        auth=self.headers.get("Authorization","")
        if not auth.startswith("Bearer ") or not TOKEN.fullmatch(auth[7:]): return None
        return c.execute("""SELECT u.username,u.role FROM rankfolio_members.sessions s JOIN rankfolio_members.users u USING(username)
                             WHERE token_hash=%s AND expires>%s AND active=1""",(token_hash(auth[7:]),int(time.time()))).fetchone()
    def login(self,c):
        data=self.body(); name=str(data.get("username","")).strip().lower(); pw=data.get("password")
        if not USER.fullmatch(name) or not isinstance(pw,str) or not 1<=len(pw)<=128: return self.send(400,{"error":"Invalid sign-in"})
        ip=client_ip(self.headers,self.client_address[0]); now=int(time.time())
        with LOGIN_LOCK:
            c.execute("DELETE FROM rankfolio_members.login_attempts WHERE at<%s",(now-WINDOW,))
            count=c.execute("SELECT count(*) AS n FROM rankfolio_members.login_attempts WHERE at>=%s AND (username=%s OR ip=%s)",(now-WINDOW,name,ip)).fetchone()["n"]
            if count>=LIMIT: return self.send(429,{"error":"Too many attempts. Try again later."})
            c.execute("INSERT INTO rankfolio_members.login_attempts(username,ip,at) VALUES(%s,%s,%s)",(name,ip,now))
            row=c.execute("SELECT username,password_hash,role,active FROM rankfolio_members.users WHERE username=%s",(name,)).fetchone()
            valid=check_password(pw,row["password_hash"] if row and row["active"] else DUMMY)
            if not row or not row["active"] or not valid:
                c.commit()
                return self.send(401,{"error":"Invalid username or password"})
            token=secrets.token_urlsafe(32)
            c.execute("DELETE FROM rankfolio_members.sessions WHERE expires<=%s",(now,))
            c.execute("INSERT INTO rankfolio_members.sessions(token_hash,username,csrf,expires) VALUES(%s,%s,%s,%s)",(token_hash(token),name,secrets.token_urlsafe(32),now+LIFETIME))
            c.execute("INSERT INTO rankfolio_members.login_log(id,username,at,ip,region) VALUES(nextval('rankfolio_members.login_log_id_seq'),%s,%s,%s,%s)",(name,now,ip,region_for(ip)))
            c.commit()
        return self.send(200,{"username":name,"role":row["role"],"token":token,"expires":now+LIFETIME})
    def handle_route(self,method):
        path=urlsplit(self.path).path
        if method=="GET" and path=="/health": return self.send(200,{"service":"rankfolio-auth","configured":bool(os.getenv("RF_AUTH_DATABASE_URL"))})
        if method=="GET" and path=="/ingress" and os.getenv("RF_INGRESS_PROBE_ENABLED")=="1":
            good,cf=ingress(self.headers,self.client_address[0])
            return self.send(200,{"edgeCandidate":good,"sentinel":str(cf) in {"8.8.8.8","1.1.1.1","9.9.9.9"},"geoDatabaseReady":bool(GEO_DB and os.path.isfile(GEO_DB))})
        if method=="GET" and path=="/ready":
            try:
                with connect() as c:
                    row=c.execute("SELECT password_hash,active,role FROM rankfolio_members.users WHERE username='pbraza'").fetchone()
                    ready=bool(row and row["active"] and row["role"]=="admin" and (row["password_hash"].startswith("pbkdf2_sha256$") or re.fullmatch(r"[0-9a-f]{32}:[0-9a-f]{64}",row["password_hash"])))
                return self.send(200 if ready else 503,{"ready":ready})
            except Exception: return self.send(503,{"ready":False})
        if self.headers.get("Origin")!=ORIGIN: return self.send(403,{"error":"Origin rejected"})
        try:
            with connect() as c:
                if method=="POST" and path=="/v1/login": return self.login(c)
                user=self.session(c)
                if not user: return self.send(401,{"error":"Sign in required"})
                if method=="GET" and path=="/v1/me": return self.send(200,user)
                if method=="POST" and path=="/v1/logout":
                    c.execute("DELETE FROM rankfolio_members.sessions WHERE token_hash=%s",(token_hash(self.headers["Authorization"][7:]),)); c.commit()
                    return self.send(200,{"ok":True})
                if path.startswith("/v1/admin/"):
                    if user["role"]!="admin": return self.send(403,{"error":"Administrator only"})
                    return self.admin(c,method,path)
                if method!="GET": return self.send(405,{"error":"Read-only endpoint"})
                if path=="/v1/scorecard/open":
                    return self.send(200,{"orders":c.execute("SELECT symbol,strategy,entry_price,mark_price,pnl_pct,mark_ms,mark_status FROM rankfolio_members.member_open_orders ORDER BY symbol,strategy").fetchall()})
                if path=="/v1/quotes":
                    return self.send(200,{"quotes":c.execute("SELECT symbol,price,day_change,source_ms,fresh FROM rankfolio_members.member_cached_quotes ORDER BY symbol").fetchall()})
                if path=="/v1/fundamentals":
                    return self.send(200,{"grades":c.execute("SELECT symbol,score,coverage,as_of,grade FROM rankfolio_members.member_fundamental_grades ORDER BY symbol").fetchall()})
                if path=="/v1/layout":
                    url=ROOT+"rankfolio-static-release/rankfolio-dist/index.html"
                elif path.startswith("/v1/market/"):
                    url=upstream(path.removeprefix("/v1/market/"))
                else: return self.send(404,{"error":"Not found"})
            if path=="/v1/layout": return self.send(200,{"html":load_snapshot(url,text=True)})
            return self.send(200,load_snapshot(url))
        except (ValueError,TypeError,json.JSONDecodeError): return self.send(400,{"error":"Invalid request"})
        except (URLError,TimeoutError): return self.send(503,{"error":"Snapshot temporarily unavailable"})
        except Exception: return self.send(503,{"error":"Authentication service temporarily unavailable"})
    def admin(self,c,method,path):
        if method=="GET" and path=="/v1/admin/users":
            return self.send(200,{"users":c.execute("SELECT username,role,active,created FROM rankfolio_members.users ORDER BY username").fetchall()})
        if method=="GET" and path=="/v1/admin/logins":
            return self.send(200,{"logins":c.execute("SELECT username,at,ip,region FROM rankfolio_members.login_log ORDER BY at DESC,id DESC LIMIT 500").fetchall()})
        if method=="POST" and path=="/v1/admin/users":
            d=self.body(); name=str(d.get("username","")).strip().lower()
            if name=="pbraza" or not USER.fullmatch(name): raise ValueError()
            action=d.get("action","create")
            if action=="create":
                row=c.execute("INSERT INTO rankfolio_members.users(username,password_hash,role,active,created) VALUES(%s,%s,'reader',1,%s) ON CONFLICT DO NOTHING RETURNING username",(name,password_hash(d.get("password")),int(time.time()))).fetchone()
                if not row: return self.send(409,{"error":"Username already exists"})
            elif action=="reset":
                row=c.execute("UPDATE rankfolio_members.users SET password_hash=%s WHERE username=%s AND role='reader' RETURNING username",(password_hash(d.get("password")),name)).fetchone()
            elif action in ("disable","enable"):
                row=c.execute("UPDATE rankfolio_members.users SET active=%s WHERE username=%s AND role='reader' RETURNING username",(int(action=="enable"),name)).fetchone()
            else: raise ValueError()
            if not row: return self.send(404,{"error":"User not found"})
            c.execute("DELETE FROM rankfolio_members.sessions WHERE username=%s",(name,))
            c.commit()
            return self.send(200,{"ok":True})
        return self.send(404,{"error":"Not found"})

def load_snapshot(url,text=False):
    now=time.monotonic()
    with LOCK:
        if url in CACHE and now-CACHE[url][0]<60: return CACHE[url][1]
        with urlopen(Request(url,headers={"User-Agent":"RankFolioReadOnly/1.0","Accept":"application/json"}),timeout=12) as r:
            raw=r.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES: raise ValueError("Snapshot too large")
        value=raw.decode("utf-8") if text else json.loads(raw)
        # Bound cached raw content size; account for parsed object overhead.
        while CACHE and (len(CACHE)>=16 or sum(x[2] for x in CACHE.values())+len(raw)>20*1024*1024):
            CACHE.pop(min(CACHE,key=lambda x:CACHE[x][0]))
        if len(raw)<=20*1024*1024: CACHE[url]=(now,value,len(raw))
        return value

class BoundedServer(ThreadingHTTPServer):
    daemon_threads=True
    slots=threading.BoundedSemaphore(8)
    def process_request(self,request,client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try: super().process_request(request,client_address)
        except Exception:
            self.slots.release()
            raise
    def process_request_thread(self,request,client_address):
        try:
            request.settimeout(20)
            super().process_request_thread(request,client_address)
        finally: self.slots.release()

if __name__=="__main__":
    try: initialize()
    except Exception: print("Admin initialization unavailable; service remains locked",flush=True)
    if os.getenv("RF_AUTH_DATABASE_URL"):
        from geoip_bootstrap import configure
        os.environ.setdefault("RF_DBIP_ENABLED","1")
        GEO_DB=configure()
    BoundedServer(("0.0.0.0",int(os.getenv("PORT","10000"))),Handler).serve_forever()
