"""Read-only provider contract tests, no account access."""
import importlib.util
import math
from pathlib import Path
import sys
import time
import types
import unittest
from unittest.mock import patch

class MarketFieldsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mocks = {
            'broker_settings':types.SimpleNamespace(PATH='/settings',digest=None,identity=None,sql=None),
            'schwab_live_view':types.SimpleNamespace(number=lambda n:type(n) in (int,float) and math.isfinite(n),provider=None),
            'schwab_market_check':types.SimpleNamespace(AuthorizationUnavailable=RuntimeError,authorized_grant=None),
        }
        spec=importlib.util.spec_from_file_location('card_fixture',Path(__file__).with_name('schwab_card_quotes.py'))
        cls.mod=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,mocks):spec.loader.exec_module(cls.mod)

    def test_equity_market_and_fundamentals(self):
        def get(path,query):
            self.assertEqual(query['fields'],'quote,fundamental')
            return {'SPY':{'realtime':False,'quote':{'lastPrice':500,'bidPrice':499.99,'askPrice':500.01,
                'totalVolume':0,'quoteTime':int(time.time()*1000),'bad':42,'mark':float('nan')},
                'fundamental':{'peRatio':20,'unexpected':'private'}}}
        row=self.mod.card_equity_quotes(get,{'SPY':'SPY'})['SPY']
        self.assertEqual(row['price'],500)
        self.assertIs(row['realtime'],False)
        self.assertEqual(row['market'],{'bid':499.99,'ask':500.01,'volume':0})
        self.assertEqual(row['fundamentals'],{'peRatio':20})

    def test_missing_and_unknown(self):
        row=self.mod.card_equity_quotes(lambda *_:{},{'X':'X'})['X']
        self.assertIsNone(row['price'])
        self.assertIsNone(row['realtime'])
        self.assertEqual(row['market'],{})

    def test_future_contract(self):
        row=self.mod.future_quotes(lambda *_:{'/ESH27':{'realtime':True,
            'quote':{'lastPrice':7400,'closePrice':7300,'openInterest':50,'tick':.25}}},{'/ES'})['/ES']
        self.assertEqual(row['contract'],'/ESH27')
        self.assertEqual(row['market']['openInterest'],50)
        self.assertEqual(row['market']['tick'],.25)

if __name__=='__main__':unittest.main()
