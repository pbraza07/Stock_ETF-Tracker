import sys
import types
import unittest
from unittest.mock import Mock, patch
import pandas as pd
from scripts import update_universe as u

class UniverseRecovery(unittest.TestCase):
    def test_verified_preferred_does_not_abort_screen(self):
        query=Mock()
        screen=Mock(return_value={"total":2,"quotes":[
            {"symbol":"JPM-PC","shortName":"JPMorgan Chase & Co. Depos","quoteType":"EQUITY"},
            {"symbol":"ABC","longName":"ABC Common Stock","currency":"USD","quoteType":"EQUITY","marketCap":120e9}
        ]})
        yf=types.SimpleNamespace(EquityQuery=query,screen=screen,Ticker=Mock(side_effect=AssertionError("Preferred is excluded before lookup")))
        with patch.dict(sys.modules,{"yfinance":yf}),patch.object(u,"directory_non_common",return_value=u.VERIFIED_NON_COMMON):
            result=u.fetch_alternate_universe(pd.DataFrame(),set())
        self.assertEqual(result.Symbol.tolist(),["ABC"])

    def test_directory_classifies_preferred_aliases(self):
        header="ACT Symbol|Security Name|CQS Symbol|ETF|Test Issue|NASDAQ Symbol\n"
        rows="WFCpL|Wells Fargo Non-Cumulative Preferred Stock|WFC^L|N|N|WFC-L\n"*501
        response=Mock(text=header+rows+"File Creation Time: 122320261800|||||\n")
        with patch.object(u.requests,"get",return_value=response):
            found=u.directory_non_common()
        self.assertIn("WFC-PL",found)
        self.assertIn("JPM-PC",found)

if __name__=="__main__":unittest.main()
