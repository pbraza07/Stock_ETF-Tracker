import unittest, math, time, types, sys, importlib.util
from unittest.mock import patch
from pathlib import Path
class OptionChainTest(unittest.TestCase):
    def test_normalization(self):
        mock=types.SimpleNamespace(**{k:None for k in ('ORIGIN','TOKEN','STOCK','ERRORS','RENEW_BEFORE_SECONDS','quote_owner','quote_session','authorized_grant','AuthorizationUnavailable','provider','reply')},number=lambda v:type(v) in (int,float) and math.isfinite(v))
        spec=importlib.util.spec_from_file_location('option_fixture',Path(__file__).with_name('schwab_option_research.py'))
        mod=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'schwab_card_quotes':mock}):spec.loader.exec_module(mod)
        now=int(time.time()*1000)
        base=dict(putCall='PUT',symbol='ABC P95',strikePrice=95,daysToExpiration=30,bid=2.5,ask=2.6,nonStandard=False,multiplier=100,volatility=25,quoteTimeInLong=now)
        data={'status':'SUCCESS','isDelayed':False,'underlying':{'last':100,'quoteTime':now},'interestRate':4,'putExpDateMap':{'2027-01-21:30':{'95':[base,dict(base,symbol='adjusted',nonStandard=True),dict(base,symbol='crossed',ask=1),dict(base,symbol='stale',quoteTimeInLong=now+100000)]}}}
        rows=mod.contracts(data,'ABC',30,now)
        self.assertTrue(rows['realtime']);self.assertEqual(rows['underlying'],100)
        self.assertEqual(len(rows['contracts']),3)
        self.assertIsNone(next(r for r in rows['contracts'] if r['symbol']=='crossed')['bid'])
        self.assertIsNone(next(r for r in rows['contracts'] if r['symbol']=='stale')['at'])
        self.assertFalse(mod.contracts(dict(data,isDelayed=True),'ABC',30,now)['realtime'])
        self.assertIsNone(mod.contracts(dict(data,isDelayed=None),'ABC',30,now)['realtime'])
    def test_explicit_refresh_bypasses_cache_but_respects_rate_limit(self):
        import re, io, json
        token='a'*64+'.'+str(int(time.time())+9999999)+'.'+'b'*64
        mock=types.SimpleNamespace(ORIGIN='https://rankfolio.onrender.com',TOKEN=re.compile(r'([a-f0-9]{64})\.([0-9]+)\.([a-f0-9]{64})'),STOCK=re.compile('[A-Z]+'),
            ERRORS=(ValueError,TypeError,AttributeError),RENEW_BEFORE_SECONDS=100,quote_owner=lambda *_:'owner',
            quote_session=lambda *_:'renewal',authorized_grant=lambda _:('hash','access'),AuthorizationUnavailable=RuntimeError,
            provider=lambda _:None,reply=lambda handler,status,payload,**kw:(status,payload),number=lambda v:type(v) in (int,float) and math.isfinite(v))
        spec=importlib.util.spec_from_file_location('option_refresh_fixture',Path(__file__).with_name('schwab_option_research.py'))
        mod=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'schwab_card_quotes':mock}):spec.loader.exec_module(mod)
        def request(refresh):
            body=json.dumps(dict(symbol='ABC',horizon=30,refresh=refresh)).encode()
            return types.SimpleNamespace(headers={'Origin':mock.ORIGIN,'Authorization':'Bearer '+token,'Content-Length':str(len(body))},rfile=io.BytesIO(body))
        with patch.object(mod,'get_chain',side_effect=[{'retrievedAt':1},{'retrievedAt':2}]) as get,patch.object(mod.time,'monotonic',side_effect=[100,100,101,102,108,108]):
            self.assertEqual(mod.request_options(request(False)),(200,{'retrievedAt':1}))
            self.assertEqual(mod.request_options(request(False)),(200,{'retrievedAt':1}))
            self.assertEqual(mod.request_options(request(True))[0],429)
            self.assertEqual(mod.request_options(request(True)),(200,{'retrievedAt':2}))
            self.assertEqual(get.call_count,2)
        self.assertEqual(mod.request_options(request('true'))[0],400)
if __name__=='__main__':unittest.main()
