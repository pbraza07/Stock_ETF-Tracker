from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from validate_extended_universe import run,symbols,CUTOFF,after_hours,MAX_GETS
class FullUniverseTest(TestCase):
    def test_pinned_162(self):
        self.assertEqual(len(symbols()),162)
        self.assertEqual(MAX_GETS,324)
        self.assertIn("ISRG",symbols())
    def test_429_stops_without_retry(self):
        seen=[]
        def get(path,p):
            seen.append(p["symbol"])
            raise HTTPError("https://api.schwabapi.com",429,"",None,None)
        report=run(get,["ISRG","MO"],emit=lambda _:None)
        self.assertEqual(seen,["ISRG"])
        self.assertEqual(report["attempted"],1)
        self.assertTrue(report["interrupted"])
        self.assertFalse(report["routingEligible"])
    def test_no_live_window(self):
        self.assertFalse(after_hours(CUTOFF))
        self.assertTrue(after_hours(CUTOFF+3600))
    def test_full_162_accounting(self):
        with patch("validate_extended_universe.assess_payload",return_value={
            "allEightScores":True,"allEightCovered":True,"strategyClockMismatches":[],
            "scoreCount":8,"coverageCount":8,"frames":{}}):
            calls=[]
            r=run(lambda p,q:calls.append((p,q)) or {},symbols(),emit=lambda _:None)
        self.assertEqual(len(calls),324)
        self.assertEqual(r["allEightCovered"],162)
        self.assertFalse(r["routingEligible"])
