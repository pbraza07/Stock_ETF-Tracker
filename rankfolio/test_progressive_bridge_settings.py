import io,unittest,types,sys
from unittest.mock import patch
from urllib.parse import urlencode
from progressive_bridge_settings import dashboard,authorize,current_owner,revoke
import scanner_progressive_bridge as bridge
from test_scanner_progressive_bridge import Handler

OWNER='a'*64
class Form:
    def __init__(self,action=None,csrf='valid',consent='on',origin='https://rankfolio-quotes.onrender.com'):
        self.command='GET' if action is None else 'POST';raw=urlencode(dict(action=action,csrf=csrf,consent=consent)).encode()
        self.headers={'Origin':origin,'Content-Length':str(len(raw))};self.rfile=io.BytesIO(raw)

class SettingsTests(unittest.TestCase):
    def setUp(self):self.statements=[]
    def sql(self,q):
        self.statements.append(q)
        if 'to_regclass' in q:return 't'
        if 'JOIN rankfolio.broker_connection' in q:return OWNER
        if 'RETURNING 1' in q:return '1'
        return ''
    def call(self,f,session=True):return dashboard(f,identity=lambda h,renew=False:(OWNER,None,'device') if session else None,digest=lambda p,v:'valid',sql=self.sql,page=lambda h,status,body:(status,body))
    def test_get_is_read_only(self):
        status,body=self.call(Form());self.assertEqual(status,200);self.assertIn('permission: authorized',body)
        self.assertFalse(any('CREATE' in s or 'UPDATE' in s or 'INSERT' in s for s in self.statements))
        self.assertIn('Real-money progressive activation is not enabled',body)
    def test_csrf_origin_and_unauthenticated_rejected(self):
        self.assertEqual(self.call(Form('authorize',csrf='bad'))[0],403)
        self.assertEqual(self.call(Form('authorize',origin='https://other.invalid'))[0],403)
        self.assertEqual(self.call(Form('authorize',origin='null'))[0],403)
        self.assertEqual(self.call(Form('authorize',origin=None))[0],403)
        self.assertEqual(self.call(Form('authorize'),session=False)[0],401)
        self.assertEqual(self.statements,[])
    def test_owner_binding_and_revoke_only_new_table(self):
        self.assertEqual(self.call(Form('authorize'))[0],200)
        self.assertTrue(any('count(*) FROM rankfolio.broker_connection)=1' in s for s in self.statements))
        self.assertTrue(any('owner_id=excluded.owner_id' in s for s in self.statements))
        self.assertEqual(self.call(Form('revoke'))[0],200)
        self.assertTrue(any('UPDATE rankfolio.progressive_bridge_binding' in s for s in self.statements))
        self.assertFalse(any('UPDATE rankfolio.broker_connection' in s or 'UPDATE rankfolio.trading_settings' in s for s in self.statements))
    def test_native_form_policy_scoped(self):
        seen=[]
        settings=types.SimpleNamespace(
            identity=lambda h,renew=False:(OWNER,None,'device'),
            digest=lambda p,v:'valid',sql=self.sql,
            page=lambda h,status,body,**kw:(seen.append(kw) or (status,body)))
        with patch.dict(sys.modules,{'broker_settings':settings}):
            self.assertEqual(dashboard(Form())[0],200)
        self.assertEqual(seen,[{'referrer_policy':'same-origin'}])
    def test_missing_or_bad_binding(self):
        self.assertIsNone(current_owner(lambda q:'f'))
        with self.assertRaises(ValueError):authorize(self.sql,"bad' owner")
    def test_explicit_stop_overrides_binding(self):
        r=bridge.request(Handler(),environ={'RF_PROGRESSIVE_SCANNER_SHADOW':'0'},binding=lambda: self.fail('binding read'),verify=lambda t:self.fail('auth'))
        self.assertEqual(r[0],503)
    def test_bound_owner_used_only_after_valid_scanner_auth(self):
        seen=[]
        def deny(t):raise ValueError()
        r=bridge.request(Handler(),environ={},binding=lambda: self.fail('binding read'),verify=deny)
        self.assertEqual(r[0],403)
        def no_grant(owner):seen.append(owner);raise ValueError()
        r=bridge.request(Handler(),environ={},binding=lambda:OWNER,verify=lambda t:None,grant=no_grant,provider_factory=lambda t:None)
        self.assertEqual(r[0],503);self.assertEqual(seen,[OWNER])
