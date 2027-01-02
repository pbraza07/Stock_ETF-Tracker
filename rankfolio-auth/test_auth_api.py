import json, os, threading, unittest
from unittest.mock import patch
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from contextlib import contextmanager
import auth_api as a

class Rows:
    def __init__(self,rows): self.rows=rows
    def fetchone(self): return self.rows[0] if self.rows else None
    def fetchall(self): return self.rows
class DB:
    def __init__(self,role): self.role=role;self.queries=[]
    def execute(self,sql,params=()):
        self.queries.append((sql,params))
        if "SELECT count(*) AS n FROM rankfolio_members.login_attempts" in sql: return Rows([{"n":0}])
        if "SELECT username,password_hash,role,active" in sql: return Rows([{"username":"reader","password_hash":self.login_hash,"role":"reader","active":1}])
        if "INSERT INTO rankfolio_members.login_log(id," in sql: raise RuntimeError("generated identity must use its default")
        if "JOIN rankfolio_members.users" in sql:
            return Rows([{"username":"pbraza" if self.role=="admin" else "reader","role":self.role}] if self.role else [])
        if "member_open_orders" in sql: return Rows([{"symbol":"ISRG","pnl_pct":1.2}])
        if "login_log ORDER" in sql: return Rows([{"username":"reader","ip":"192.0.2.1","region":"Unavailable","at":1}])
        return Rows([])
    def commit(self): pass

class Tests(unittest.TestCase):
    def test_password(self):
        h=a.password_hash("example-password")
        self.assertTrue(a.check_password("example-password",h))
        self.assertFalse(a.check_password("wrong",h))
        self.assertFalse(a.check_password("x","legacy"))
        with self.assertRaises(ValueError): a.password_hash("short")
    def test_legacy_password(self):
        salt=bytes(16)
        digest=a.hashlib.scrypt(b"existing-password",salt=salt,n=2**17,r=8,p=1,dklen=32,maxmem=160*1024*1024).hex()
        self.assertTrue(a.check_password("existing-password",salt.hex()+":"+digest))
        self.assertFalse(a.check_password("wrong",salt.hex()+":"+digest))
    def test_snapshot_allowlist(self):
        self.assertTrue(a.upstream("charts/BRK-B.json").endswith("/charts/BRK-B.json"))
        for path in ["../broker","https://evil.test/","api/schwab/connect","charts/../market.json","index.html","market.json?x=1"]:
            with self.assertRaises(ValueError): a.upstream(path)
    def test_ip(self):
        self.assertEqual(a.client_ip({"X-Forwarded-For":"1.1.1.1, 8.8.8.8, 10.0.0.2"},"10.1.0.1"),"Unknown")
        headers={"X-Forwarded-For":"8.8.8.8","CF-Connecting-IP":"8.8.8.8","CF-Ray":"trace","Rndr-Id":"id"}
        with patch.dict(os.environ,{"RF_RENDER_EDGE_VERIFIED":"1"}):
            self.assertEqual(a.client_ip(headers,"127.0.0.1"),"8.8.8.8")
            self.assertEqual(a.client_ip({**headers,"X-Forwarded-For":"1.1.1.1, 8.8.8.8"},"127.0.0.1"),"Unknown")
    def setUp(self):
        self.server=ThreadingHTTPServer(("127.0.0.1",0),a.Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.db=DB("reader")
        @contextmanager
        def fake(): yield self.db
        self.patch=patch.object(a,"connect",fake);self.patch.start()
    def tearDown(self):
        self.patch.stop();self.server.shutdown();self.server.server_close()
    def request(self,method,path,origin=a.ORIGIN,token=True,body=None):
        h={"Origin":origin,"Content-Type":"application/json"}
        if token: h["Authorization"]="Bearer "+"a"*43
        con=HTTPConnection("127.0.0.1",self.server.server_port,timeout=2)
        con.request(method,path,body=json.dumps(body) if body is not None else None,headers=h)
        r=con.getresponse();data=r.read();con.close()
        return r.status,json.loads(data) if data else {}
    def test_no_auth(self):
        for route in ["/v1/scorecard/open","/v1/market/market.json","/v1/admin/logins"]:
            self.assertEqual(self.request("GET",route,token=False)[0],401)
    def test_reader_login_uses_generated_identity(self):
        self.db.login_hash=a.password_hash("long-test-password")
        status,payload=self.request("POST","/v1/login",token=False,body={"username":"reader","password":"long-test-password"})
        self.assertEqual(status,200)
        self.assertEqual(payload["role"],"reader")
        audit=[q for q in self.db.queries if "INSERT INTO rankfolio_members.login_log" in q[0]]
        self.assertEqual(len(audit),1)
        self.assertIn("login_log(username,at,ip,region)",audit[0][0])
        self.assertEqual(audit[0][1][0],"reader")
    def test_reader_cannot_write(self):
        self.assertEqual(self.request("POST","/v1/admin/users",body={"username":"test","password":"testpass"})[0],403)
        self.assertEqual(self.request("GET","/v1/admin/logins")[0],403)
        self.assertEqual(self.request("POST","/v1/scorecard/open",body={})[0],405)
        self.assertEqual(self.request("POST","/api/schwab/connect",body={})[0],405)
        self.assertEqual(self.request("GET","/api/schwab/live-data")[0],404)
        self.assertFalse(any("INSERT" in q[0] or "UPDATE" in q[0] for q in self.db.queries))
    def test_reader_scorecard(self):
        status,payload=self.request("GET","/v1/scorecard/open")
        self.assertEqual(status,200); self.assertEqual(payload["orders"][0]["symbol"],"ISRG")
    def test_admin_read(self):
        self.db.role="admin"
        self.assertEqual(self.request("GET","/v1/admin/logins")[0],200)
        self.assertEqual(self.request("POST","/v1/admin/users",body={"username":"pbraza","action":"disable"})[0],400)
    def test_origin(self):
        self.assertEqual(self.request("GET","/v1/me",origin="https://evil.test")[0],403)
    def test_disabled_session(self):
        self.db.role=None
        self.assertEqual(self.request("GET","/v1/me")[0],401)
    def test_market_proxy_requires_exact_path(self):
        self.assertEqual(self.request("GET","/v1/market/../secrets")[0],400)
        with patch.object(a,"load_snapshot",return_value={"stocks":{}}) as mock:
            self.assertEqual(self.request("GET","/v1/market/market.json")[0],200)
            mock.assert_called_once_with(a.ROOT+"rankfolio-static-release/rankfolio-dist/market.json")
if __name__=="__main__": unittest.main()
