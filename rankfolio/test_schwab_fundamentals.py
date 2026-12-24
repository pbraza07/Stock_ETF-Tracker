import importlib.util
import math
import sys
import types
import unittest
from unittest.mock import Mock,patch
from pathlib import Path

class Fundamentals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mocks={'broker_settings':types.SimpleNamespace(PATH='/settings',digest=None,identity=None,sql=None),
               'schwab_live_view':types.SimpleNamespace(number=lambda n:type(n) in (int,float) and math.isfinite(n),provider=None),
               'schwab_market_check':types.SimpleNamespace(AuthorizationUnavailable=RuntimeError,authorized_grant=None)}
        with patch.dict(sys.modules,mocks):
            import schwab_card_quotes
            import schwab_fundamentals
        cls.mod=schwab_fundamentals

    def test_dedicated_projection(self):
        def get(path,query):
            self.assertEqual(path,'/marketdata/v1/instruments')
            self.assertEqual(query,{'symbol':'BRK/B,AAPL','projection':'fundamental'})
            return {'instruments':[
                {'symbol':'BRK/B','fundamental':{'epsTTM':8.05,'vol10DayAvg':1234,'avg3MonthVolume':456,'marketCap':5000,'grossMarginTTM':50,'netProfitMarginTTM':22,'currentRatio':1.5,'returnOnEquity':12,'peRatio':20,'dividendYield':0,'unknown':'ignored'}},
                {'symbol':'AAPL','fundamental':{'beta':float('nan'),'eps':None,'peRatio':40}},
                {'symbol':'OTHER','fundamental':{'peRatio':4}}]}
        rows=self.mod.instrument_fundamentals(get,['BRK-B','AAPL'])
        self.assertEqual(set(rows),{'BRK-B','AAPL'})
        self.assertEqual(rows['BRK-B']['eps'],8.05)
        self.assertEqual(rows['BRK-B']['avg10DaysVolume'],1234)
        self.assertEqual(rows['BRK-B']['avg3MonthsVolume'],456)
        self.assertEqual(rows['BRK-B']['dividendYield'],0)
        self.assertEqual(rows['AAPL'],{'peRatio':40})
        self.assertNotIn('unknown',rows['BRK-B'])
    def test_durable_cache_merge(self):
        sql=Mock(return_value='{}')
        stub=types.SimpleNamespace(sql=sql)
        with patch.dict(sys.modules,{'broker_settings':stub}):
            self.mod.write_cache('a'*64,{'AAPL':{'peRatio':20}},123)
            self.assertIn('fields=schwab_fundamental_cache.fields || excluded.fields',sql.call_args.args[0])
            self.assertIn('WHERE excluded.checked_ms>=',sql.call_args.args[0])
            self.mod.read_cache('a'*64,['AAPL'])
            self.assertIn("owner_id='"+'a'*64+"'",sql.call_args.args[0])
            self.assertIn("symbol IN ('AAPL')",sql.call_args.args[0])
    def test_empty_data_not_invented(self):
        self.assertEqual(self.mod.instrument_fundamentals(lambda *_:{'instruments':[{'symbol':'AAPL','fundamental':{}}]},['AAPL']),{})
        with self.assertRaises(ValueError):self.mod.instrument_fundamentals(lambda *_:{},['AAPL'])

if __name__=='__main__':unittest.main()
