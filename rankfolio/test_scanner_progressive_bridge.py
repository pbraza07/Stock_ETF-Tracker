import io,json,unittest
from copy import deepcopy
from unittest.mock import patch
from urllib.error import HTTPError
import scanner_progressive_bridge as bridge
from scanner_progressive_client import compare
from schwab_technical_grades import ALL_FRAMES

class Handler:
    def __init__(self,body={'symbol':'AAPL'},auth='Bearer pretend'):
        raw=json.dumps(body).encode();self.rfile=io.BytesIO(raw)
        self.headers={'Authorization':auth,'Content-Length':str(len(raw))}
    def send_json(self,status,payload):return status,payload

class BridgeTests(unittest.TestCase):
    def setUp(self):
        bridge.CALLS.clear();bridge.BLOCKED_UNTIL=0
        self.env={'RF_PROGRESSIVE_SCANNER_SHADOW':'1','RF_SCANNER_MARKET_OWNER':'a'*64}
        self.now=1798488480
        self.calls=[]
    def request(self,handler=None,env=None,verify=None,grant=None):
        return bridge.request(handler or Handler(),environ=self.env if env is None else env,
            verify=verify or (lambda t: self.calls.append(('verify',t))),
            grant=grant or (lambda owner:(None,'mockAccess')),
            provider_factory=lambda token:lambda path,params:self.calls.append((path,params)) or {},clock=lambda:self.now)
    def test_disabled_and_unconfigured_do_not_authenticate(self):
        self.assertEqual(self.request(env={})[0],503)
        self.assertEqual(self.request(env={'RF_PROGRESSIVE_SCANNER_SHADOW':'1'})[0],503)
        self.assertEqual(self.calls,[])
    def test_bad_identity_and_out_of_scope(self):
        def reject(t):raise ValueError()
        self.assertEqual(self.request(verify=reject)[0],403)
        self.assertEqual(self.request(Handler({'symbol':'NOTREAL'}))[0],400)
        self.assertEqual(self.request(Handler({'symbol':'AAPL','submitOrder':True}))[0],400)
    def test_verified_request_only_market_history(self):
        def fake(get,symbol,cutoff,clock):
            self.assertEqual(symbol,'AAPL');self.assertEqual(cutoff,self.now)
            get('/marketdata/v1/pricehistory',{'symbol':symbol})
            return {'routingEligible':False,'publishedGradesChanged':False}
        with patch.object(bridge,'snapshot',fake):self.assertEqual(self.request()[0],200)
        self.assertEqual(self.calls[-1][0],'/marketdata/v1/pricehistory')
    def test_provider_denies_non_marketdata_and_budget(self):
        get=bridge.bounded(lambda p,q:None,monotonic=lambda:100)
        with self.assertRaises(ValueError):get('/trader/v1/accounts',{})
        for _ in range(6):get('/marketdata/v1/pricehistory',{})
        with self.assertRaises(bridge.BudgetExhausted):get('/marketdata/v1/pricehistory',{})
    def test_budget_configuration_is_explicit_and_bounded(self):
        self.assertEqual(self.request(env=dict(self.env,RF_SCANNER_HISTORY_GETS_PER_MINUTE='120'))[0],503)
        self.assertEqual(self.calls,[])
        get=bridge.bounded(lambda p,q:None,monotonic=lambda:100,limit=12)
        for _ in range(12):get('/marketdata/v1/pricehistory',{})
        with self.assertRaises(bridge.BudgetExhausted):get('/marketdata/v1/pricehistory',{})
    def test_grant_failure_never_calls_provider(self):
        def fail(owner):raise ValueError()
        self.assertEqual(self.request(grant=fail)[0],503)
        self.assertEqual(len(self.calls),1)
    def test_429_pauses_provider(self):
        def fail(p,q):raise HTTPError('https://example.invalid',429,'limited',None,None)
        get=bridge.bounded(fail,monotonic=lambda:100)
        with self.assertRaises(HTTPError):get('/marketdata/v1/pricehistory',{})
        with self.assertRaises(bridge.BudgetExhausted):get('/marketdata/v1/pricehistory',{})
    def test_comparison_published_unchanged_and_clock_gate(self):
        p={f:{'score':75,'time':self.now,'entry':{'example':True}} for f in ALL_FRAMES};orig=deepcopy(p)
        row=dict(source='Schwab',score=85,time=self.now,expectedClose=self.now,strategyExpectedClose=self.now,
                 keepPublishedGrade=False,chartClockCompatibleWithStrategy=True,routingEligible=False)
        sh=dict(symbol='AAPL',mode='progressive-shadow',asOf=self.now,routingEligible=False,publishedGradesChanged=False,
                frames={f:dict(row) for f in ALL_FRAMES})
        sh['frames']['4H']['chartClockCompatibleWithStrategy']=False
        sh['frames']['1H']['time']-=3600
        r=compare('AAPL',p,sh,self.now)
        self.assertEqual(p,orig);self.assertEqual(r['strategyAlignedCount'],6)
        self.assertFalse(r['routingEligible']);self.assertEqual(r['frames']['4H']['source'],'existing-published')
        self.assertEqual(r['frames']['1H']['published'],orig['1H'])
        r=compare('AAPL',p,sh,self.now+121);self.assertEqual(r['strategyAlignedCount'],0)
        self.assertEqual(p,orig)

    def test_disconnect_is_single_reply_and_releases_lock(self):
        class Disconnect(Handler):
            def __init__(self):
                super().__init__();self.statuses=[]
            def send_json(self,status,payload):
                self.statuses.append(status)
                raise BrokenPipeError()
        handler=Disconnect()
        def fake(get,symbol,cutoff,clock):
            get('/marketdata/v1/pricehistory',{'symbol':symbol})
            return {'routingEligible':False,'publishedGradesChanged':False}
        with patch.object(bridge,'snapshot',fake),patch('builtins.print') as printer:
            self.assertIsNone(self.request(handler))
            self.assertEqual(handler.statuses,[200])
            line=printer.call_args.args[0]
            self.assertIn('"delivered": false',line)
            self.assertIn('"providerCalls": 1',line)
            self.assertNotIn('mockAccess',line)
            self.assertNotIn('pretend',line)
        self.assertTrue(bridge.LIMIT.acquire(blocking=False))
        bridge.LIMIT.release()
