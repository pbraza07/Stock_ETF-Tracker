from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from validate_extended_universe import run,symbols,CUTOFF,after_hours,MAX_GETS,selected_batch
class FullUniverseTest(TestCase):
    def test_pinned_162(self):
        self.assertEqual(len(symbols()),162)
        self.assertEqual(MAX_GETS,324)
        self.assertIn("ISRG",symbols())
    def test_batches_partition_all_162_without_duplicates(self):
        names=symbols()
        batches=[selected_batch(names,i) for i in range(4)]
        self.assertEqual([len(batch) for batch in batches],[41,41,41,39])
        self.assertEqual([s for group in batches for s in group],names)
        with self.assertRaises(Exception):selected_batch(names,4)
        with self.assertRaises(Exception):selected_batch(names,-1)
        self.assertEqual(selected_batch(names,1,8),names[49:82])
        with self.assertRaises(Exception):selected_batch(names,1,41)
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
