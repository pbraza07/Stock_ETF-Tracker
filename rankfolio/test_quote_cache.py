import json
import sys
import time
import types
import unittest
from unittest.mock import Mock, patch
import schwab_quote_cache as cache

class QuoteCache(unittest.TestCase):
    def test_invalid_data(self):
        t=int(time.time()*1000)
        for q in ({}, {"price":100,"at":t,"change":None},{"price":0,"at":t,"change":0},{"price":100,"at":t+10000,"change":1}):
            self.assertFalse(cache.valid_quote(q,t))
        self.assertTrue(cache.valid_quote({"price":100,"at":t,"change":0},t))

    def test_owner_and_symbol_validation(self):
        with self.assertRaises(ValueError):cache.checked_owner("invalid")
        self.assertEqual(cache.symbols_list(["AAPL","AAPL","/ES","invalid","' OR 1=1"]),["/ES","AAPL"])

    def test_read_and_write_scope(self):
        owner="a"*64
        t=int(time.time()*1000)
        quote={"price":100,"change":1,"at":t}
        stub=types.SimpleNamespace(sql=Mock(return_value=json.dumps({"AAPL":quote})))
        with patch.dict(sys.modules,{"broker_settings":stub}):
            self.assertEqual(cache.write(owner,{"AAPL":quote,"MSFT":{}},True),1)
            self.assertIn("greatest(excluded.source_ms",stub.sql.call_args.args[0])
            self.assertEqual(cache.read_cache(owner,["AAPL"]),{"AAPL":quote})
            self.assertIn("owner_id='"+owner+"'",stub.sql.call_args.args[0])
            self.assertIn("symbol IN ('AAPL')",stub.sql.call_args.args[0])

    def test_catalog(self):
        data={"stocks":{"AAPL":{},"JPM":{}},"funds":{"SPY":{},"UK":{"settled":{"currency":"GBP"}}}}
        self.assertEqual(cache.catalog_symbols(lambda req:data),cache.BASELINE|{"JPM"})

if __name__=="__main__":unittest.main()
