import hashlib
import io
import tempfile
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace, ModuleType
import sys
from urllib.error import HTTPError
from pathlib import Path
from urllib.parse import urlencode
from layouts import LAYOUT_COOKIE, presentation
from setup_wsgi import SetupLocked
from member_portal import (App, Store, ADMIN, COOKIE, client_ip, market_projection,
                            performance_projection, password_hash, password_matches, PublishedData, PRIVATE_URLS, URLS, region_for, render_edge_ip, ingress_probe)
import ipaddress

ORIGIN='https://members.example.test'
def fast_hash(value):
    if not 6<=len(value)<=128: raise ValueError('Password must contain 6–128 characters.')
    return hashlib.sha256(value.encode()).hexdigest()
def fast_matches(value, encoded):
    try: return fast_hash(value)==encoded
    except ValueError: return False

class Fixture:
    def get(self,key):
        if key=='market':
            return {'groups':[[{'symbol':'XYZ','rank':1,'sector':'Tech','score':99,'driver':'SOURCESECRET'}],[],[]],
                    'stocks':{'XYZ':{'name':'Example <script>','price':100,'change':1,'targetSource':'SOURCESECRET'}}}
        return {'updatedAt':1798569536,'rows':[{'symbol':'XYZ','strategyVersion':'V2','status':'open','entryPrice':100,'markPrice':101,
                    'netReturn':1,'entryAt':1798566000,'markAt':1798569300,'accountNumber':'PRIVATE-ACCOUNT','id':'PRIVATE-ID',
                    'weightedScore':89,'entryChecks':{'source':'SOURCESECRET'}}]}

class PortalTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.now=1798569536
        self.store=Store(str(Path(self.tmp.name)/'auth.db'),clock=lambda:self.now,hash_fn=fast_hash,match_fn=fast_matches)
        self.store.bootstrap('AdminStrongPass123')
        self.store.create(ADMIN,'reader1','ReaderStrongPass123')
        self.app=App(self.store,ORIGIN,data=Fixture())
    def tearDown(self):self.tmp.cleanup()
    def call(self,path='/',method='GET',form=None,token=None,origin=ORIGIN,query='',layout=None,peer='203.0.113.17',forwarded=None):
        body=urlencode(form or {}).encode();out={}
        env={'PATH_INFO':path,'REQUEST_METHOD':method,'QUERY_STRING':query,'CONTENT_LENGTH':str(len(body)),
             'CONTENT_TYPE':'application/x-www-form-urlencoded','wsgi.input':io.BytesIO(body),'REMOTE_ADDR':peer}
        if forwarded is not None:env['HTTP_X_FORWARDED_FOR']=forwarded
        if origin:env['HTTP_ORIGIN']=origin
        if token:env['HTTP_COOKIE']=COOKIE+'='+token
        if layout:env['HTTP_COOKIE']=env.get('HTTP_COOKIE','')+'; '+LAYOUT_COOKIE+'='+layout
        def start(status,headers):out['status']=int(status.split()[0]);out['headers']=dict(headers)
        out['body']=b''.join(self.app(env,start)).decode()
        return out
    def signed(self,name='reader1'):
        pw='AdminStrongPass123' if name==ADMIN else 'ReaderStrongPass123'
        r=self.call('/login','POST',{'username':name,'password':pw})
        self.assertEqual(r['status'],303)
        raw=r['headers']['Set-Cookie']
        for part in ['Secure','HttpOnly','SameSite=Strict','Path=/']: self.assertIn(part,raw)
        token=raw.split(';')[0].split('=',1)[1]
        return token,self.store.session(token)['csrf']
    def test_unauthed_all_protected_routes(self):
        for path in ('/','/scorecard','/settings','/admin','/api/schwab/connect'):
            r=self.call(path);self.assertEqual(r['status'],303);self.assertEqual(r['headers']['Location'],'/login')
    def test_reader_navigation_and_sanitization(self):
        token,_=self.signed()
        r=self.call(token=token)
        self.assertEqual(r['status'],200);self.assertIn('Market Leaders',r['body'])
        self.assertNotIn('SOURCESECRET',r['body']);self.assertNotIn('<script>',r['body'])
        for mode in ('0','1','2'):
            b=self.call(token=token,query='mode='+mode)['body'];self.assertIn('How stocks are ranked',b)
        r=self.call('/scorecard',token=token)
        self.assertIn('Modeled'.lower(),r['body'].lower());self.assertIn('1.00%',r['body'])
        self.assertNotIn('PRIVATE-ACCOUNT',r['body']);self.assertNotIn('PRIVATE-ID',r['body'])
        s=self.call('/settings',token=token)['body'];self.assertNotIn('Manage user accounts',s);self.assertNotIn('brokerage',s)
    def test_reader_cannot_mutate_or_open_admin(self):
        token,csrf=self.signed()
        self.assertEqual(self.call('/admin',token=token)['status'],403)
        for path in ('/admin/create','/admin/change','/api/schwab/settings','/api/schwab/connect','/push/register'):
            self.assertEqual(self.call(path,'POST',{'csrf':csrf,'username':'evil','password':'123456','role':'admin'},token)['status'],403)
        self.assertEqual(self.call('/api/schwab/connect',token=token)['status'],404)
    def test_admin_create_and_log(self):
        token,csrf=self.signed(ADMIN)
        self.assertEqual(self.call('/admin/create','POST',{'csrf':csrf,'username':'testuser','password':'ABCdef12','role':'admin'},token)['status'],303)
        new=self.store.login('testuser','ABCdef12','8.8.8.8','Example region')
        self.assertEqual(self.store.session(new)['role'],'reader')
        b=self.call('/admin',token=token)['body'];self.assertIn('testuser',b);self.assertIn('8.8.8.8',b);self.assertIn('Example region',b)
        self.assertIn('Login activity',b);self.assertNotIn('ABCdef12',b)
    def test_csrf_and_origin(self):
        token,csrf=self.signed(ADMIN)
        self.assertEqual(self.call('/admin/create','POST',{'csrf':'bad','username':'evil','password':'123456'},token)['status'],403)
        self.assertEqual(self.call('/admin/create','POST',{'csrf':csrf,'username':'evil','password':'123456'},token,origin='https://evil.test')['status'],403)
        self.assertEqual(self.call('/login','POST',{'username':ADMIN,'password':'AdminStrongPass123'},origin=None)['status'],403)
    def test_native_same_origin_form_policy(self):
        # Native navigation-mode form submissions can send Origin: null under
        # no-referrer. Preserve the exact origin requirement; correct the policy
        # on every page containing a form, including failed logins.
        login=self.call('/login')
        self.assertEqual(login['headers']['Referrer-Policy'],'same-origin')
        form={'username':ADMIN,'password':'AdminStrongPass123'}
        for origin in (None,'null','https://evil.test',ORIGIN+'.evil.test','http://members.example.test'):
            rejected=self.call('/login','POST',form,origin=origin)
            self.assertEqual(rejected['status'],403)
            self.assertIn('Return to sign in',rejected['body'])
        invalid=self.call('/login','POST',dict(form,password='WrongPass123'))
        self.assertEqual(invalid['status'],401)
        self.assertEqual(invalid['headers']['Referrer-Policy'],'same-origin')
        self.assertIn('Sign in failed',invalid['body'])
        token,csrf=self.signed(ADMIN)
        for path in ('/','/admin','/settings','/scorecard'):
            self.assertEqual(self.call(path,token=token)['headers']['Referrer-Policy'],'same-origin')
        self.assertEqual(self.call('/logout','POST',{'csrf':csrf},token,origin='null')['status'],403)
        self.assertIsNotNone(self.store.session(token))
        self.assertEqual(self.call('/logout','POST',{'csrf':csrf},token)['status'],303)

    def test_disable_reset_revokes_session(self):
        token,csrf=self.signed(ADMIN);read,_=self.signed()
        self.assertEqual(self.call('/admin/change','POST',{'csrf':csrf,'username':'reader1','action':'disable'},token)['status'],303)
        self.assertIsNone(self.store.session(read))
        self.assertIsNone(self.store.login('reader1','ReaderStrongPass123','8.8.8.8','Unknown'))
        self.store.change(ADMIN,'reader1','enable');new,_=self.signed()
        self.store.change(ADMIN,'reader1','reset','newPassword123');self.assertIsNone(self.store.session(new))
        self.assertIsNotNone(self.store.login('reader1','newPassword123','8.8.8.8','Unknown'))
    def test_admin_cannot_be_replaced(self):
        self.assertFalse(self.store.bootstrap('different'))
        with self.assertRaises(ValueError):self.store.create(ADMIN,'PBRAZA','123456')
        with self.assertRaises(ValueError):self.store.change(ADMIN,ADMIN,'disable')
        self.assertIsNone(self.store.login(ADMIN,'different','8.8.8.8','Unknown'))
        with self.assertRaises(PermissionError):self.store.create('reader1','someone','123456')
    def test_minimum_and_rate_limit(self):
        with self.assertRaises(ValueError):self.store.create(ADMIN,'shortpw','12345')
        self.store.create(ADMIN,'sixchars','123456')
        for _ in range(6):self.assertIsNone(self.store.login('sixchars','wrong!!','8.8.8.8','Unknown'))
        self.assertIsNone(self.store.login('sixchars','123456','8.8.8.8','Unknown'))
        self.now+=901
        self.assertIsNotNone(self.store.login('sixchars','123456','8.8.8.8','Unknown'))
    def test_logout_and_expiration(self):
        token,csrf=self.signed()
        self.assertEqual(self.call('/logout','POST',{'csrf':csrf},token)['status'],303)
        self.assertIsNone(self.store.session(token))
        token,_=self.signed();self.now+=43200
        self.assertIsNone(self.store.session(token))
    def test_ip_forwarding_does_not_trust_user_supplied_address(self):
        proxy=[ipaddress.ip_network('10.0.0.0/8')]
        self.assertEqual(client_ip('9.9.9.9','8.8.8.8',proxy),'9.9.9.9')
        self.assertEqual(client_ip('10.0.0.5','8.8.8.8',[]),'Unknown')
        self.assertEqual(client_ip('203.0.113.7','8.8.8.8',proxy),'Unknown')
        self.assertEqual(client_ip('10.0.0.5','8.8.8.8, 192.168.1.1',proxy),'Unknown')
        self.assertEqual(client_ip('10.0.0.5','224.0.0.5',proxy),'Unknown')
        self.assertEqual(client_ip('10.0.0.5','1.1.1.1, 8.8.8.8, 10.0.0.6',proxy),'8.8.8.8')
        self.assertEqual(client_ip('10.0.0.5','not-an-ip',proxy),'Unknown')
    def test_edge_mode_is_gated_and_requires_corroborated_headers(self):
        good={'REMOTE_ADDR':'127.0.0.1','HTTP_X_FORWARDED_FOR':'8.8.8.8, 10.0.0.2','HTTP_CF_CONNECTING_IP':'8.8.8.8','HTTP_CF_RAY':'fixture','HTTP_RNDR_ID':'fixture'}
        self.assertEqual(render_edge_ip(good),'8.8.8.8')
        self.assertEqual(self.app.resolve_ip(good),'Unknown')
        self.app.edge_verified=True
        self.assertEqual(self.app.resolve_ip(good),'8.8.8.8')
        for bad in (dict(good,REMOTE_ADDR='10.0.0.5'),dict(good,HTTP_X_FORWARDED_FOR='1.1.1.1, 8.8.8.8'),dict(good,HTTP_CF_CONNECTING_IP='1.1.1.1'),dict(good,HTTP_RNDR_ID=''),dict(good,HTTP_CF_RAY=''),dict(good,HTTP_CF_CONNECTING_IP='127.0.0.1')):
            self.assertEqual(render_edge_ip(bad),'Unknown')
        probe=ingress_probe(good)
        self.assertTrue(probe['candidateUsable'])
        self.assertNotIn('8.8.8.8',str(probe))
        self.assertNotIn('fixture',str(probe))

    def test_region_lookup_and_authenticated_audit_path(self):
        # Synthetic resolver only: no external IP lookup or real visitor data.
        mock=Mock()
        mock.__enter__=Mock(return_value=mock)
        mock.__exit__=Mock(return_value=False)
        mock.city.return_value=SimpleNamespace(subdivisions=SimpleNamespace(most_specific=SimpleNamespace(name='Test Region')),country=SimpleNamespace(name='Test Country'))
        pkg=ModuleType('geoip2'); dbmod=ModuleType('geoip2.database')
        dbmod.Reader=Mock(return_value=mock);pkg.database=dbmod
        self.app=App(self.store,ORIGIN,data=Fixture(),trusted=['10.0.0.0/24'],geo_db='fixture.mmdb')
        with patch.dict(sys.modules,{'geoip2':pkg,'geoip2.database':dbmod}):
            self.assertEqual(region_for('10.0.0.5','fixture.mmdb'),'Unknown')
            self.assertEqual(region_for('8.8.8.8',None),'Unknown')
            reply=self.call('/login','POST',{'username':ADMIN,'password':'AdminStrongPass123'},peer='10.0.0.5',forwarded='1.1.1.1, 8.8.8.8')
            self.assertEqual(reply['status'],303)
            token=reply['headers']['Set-Cookie'].split(';')[0].split('=',1)[1]
            _,logs=self.store.admin_data(ADMIN)
            self.assertEqual(logs[0]['ip'],'8.8.8.8')
            self.assertEqual(logs[0]['region'],'Test Region, Test Country')
            mock.city.assert_called_once_with('8.8.8.8')
            self.assertIn('Test Region, Test Country',self.call('/admin',token=token)['body'])
            mock.city.side_effect=OSError('test')
            self.assertEqual(region_for('8.8.8.8','fixture.mmdb'),'Unknown')

    def test_role_specific_layouts_and_global_original(self):
        admin,csrf=self.signed(ADMIN);reader,_=self.signed()
        b=self.call(token=admin)['body'];self.assertIn('data-layout="institutional"',b);self.assertIn('Original layout',b)
        r=self.call('/admin/layout','POST',{'csrf':csrf,'layout':'heatmap','return':'/'},admin)
        self.assertEqual(r['status'],303);self.assertIn(LAYOUT_COOKIE+'=heatmap',r['headers']['Set-Cookie'])
        b=self.call(token=admin,layout='heatmap')['body'];self.assertIn('data-layout="heatmap"',b);self.assertIn('Sector heatmap',b)
        self.assertIn('1 of 1 with data',b)
        for path in ('/','/settings','/admin','/scorecard'):
            self.assertIn('data-layout="original"',self.call(path,token=admin,layout='original')['body'])
        self.assertIn('data-layout="strategy"',self.call('/scorecard',token=admin,layout='heatmap')['body'])
        self.assertIn('data-layout="member"',self.call(token=reader,layout='heatmap')['body'])
        self.assertNotIn('Open original RankFolio workspace',self.call(token=reader)['body'])
        self.assertIn('data-layout="strategy"',self.call('/scorecard',token=reader,layout='original')['body'])
        self.assertIn('Average return across scored open records',self.call('/scorecard',token=reader)['body'])
        self.assertEqual(self.call('/admin/layout','POST',{'csrf':self.store.session(reader)['csrf'],'layout':'original','return':'/'},reader)['status'],403)
        self.assertEqual(self.call('/admin/layout','POST',{'csrf':csrf,'layout':'heatmap','return':'https://evil.test'},admin)['status'],400)
        self.assertEqual(self.call('/admin/layout','POST',{'csrf':'invalid','layout':'heatmap','return':'/'},admin)['status'],403)
    def test_setup_locked_has_no_login_or_private_data(self):
        app=SetupLocked()
        for path in ('/','/login','/scorecard','/admin','/ready','/api/schwab/connect'):
            result={}
            def start(status,headers):result['status']=status
            html=b''.join(app({'PATH_INFO':path,'REQUEST_METHOD':'GET'},start)).decode()
            self.assertTrue(result['status'].startswith('503'))
            self.assertNotIn('name="password"',html);self.assertNotIn('Actual tracked orders',html)
        result={}
        def start(status,headers):result['status']=status
        raw=b''.join(app({'PATH_INFO':'/health','REQUEST_METHOD':'GET'},start))
        self.assertTrue(result['status'].startswith('200'));self.assertIn(b'"memberReady":false',raw)
    def test_admin_password_rotation(self):
        admin,csrf=self.signed(ADMIN); other,_=self.signed(ADMIN); reader,r_csrf=self.signed()
        form={'csrf':csrf,'current':'AdminStrongPass123','replacement':'DifferentSafePass123','confirm':'DifferentSafePass123'}
        self.assertEqual(self.call('/admin/password','POST',dict(form,csrf=r_csrf),reader)['status'],403)
        self.assertEqual(self.call('/admin/password','POST',form,admin,origin='https://evil.test')['status'],403)
        self.assertEqual(self.call('/admin/password','POST',dict(form,csrf='bad'),admin)['status'],403)
        for bad in (dict(form,current='WrongPass'),dict(form,confirm='different'),dict(form,replacement='12345',confirm='12345')):
            self.assertEqual(self.call('/admin/password','POST',bad,admin)['status'],400)
            self.assertIsNotNone(self.store.session(admin))
        self.assertEqual(self.call('/admin/password','POST',form,admin)['status'],303)
        self.assertIsNone(self.store.session(admin));self.assertIsNone(self.store.session(other))
        self.assertIsNotNone(self.store.session(reader))
        self.assertIsNone(self.store.login(ADMIN,'AdminStrongPass123','8.8.8.8','Unknown'))
        self.assertIsNotNone(self.store.login(ADMIN,'DifferentSafePass123','8.8.8.8','Unknown'))

    def test_private_feed_fixed_urls_and_fail_closed(self):
        opener=Mock();opener.open.return_value=io.BytesIO(b'{"rows":[]}')
        data=PublishedData(private_required=True,read_token='fixture-token',opener=opener)
        self.assertEqual(data.get('performance'),{'rows':[]})
        req=opener.open.call_args.args[0]
        self.assertEqual(req.full_url,PRIVATE_URLS['performance'])
        self.assertEqual(req.get_header('Authorization'),'Bearer fixture-token')
        self.assertEqual(data.get('performance'),{'rows':[]});self.assertEqual(opener.open.call_count,1)
        with self.assertRaises(ValueError):data.get('https://untrusted.example')
        missing=Mock()
        with self.assertRaises(ValueError):PublishedData(private_required=True,read_token='',opener=missing).get('market')
        missing.open.assert_not_called()
        denied=Mock();denied.open.side_effect=HTTPError(PRIVATE_URLS['market'],403,'Forbidden',{},None)
        with self.assertRaises(HTTPError):PublishedData(private_required=True,read_token='fixture-token',opener=denied).get('market')
        self.assertEqual(denied.open.call_count,1)
        public=Mock();public.open.return_value=io.BytesIO(b'{}')
        PublishedData(private_required=False,read_token='',opener=public).get('market')
        self.assertEqual(public.open.call_args.args[0].full_url,URLS['market'])
        self.assertIsNone(public.open.call_args.args[0].get_header('Authorization'))

    def test_real_password_hash(self):
        encoded=password_hash('123456');self.assertNotEqual(encoded,'123456');self.assertEqual(len(encoded.split(':')[1]),64)
        self.assertTrue(password_matches('123456',encoded));self.assertFalse(password_matches('123457',encoded))
        self.assertNotEqual(encoded,password_hash('123456'))

if __name__=='__main__':unittest.main()
