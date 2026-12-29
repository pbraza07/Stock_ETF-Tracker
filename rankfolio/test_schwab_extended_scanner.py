import unittest
from datetime import date
from schwab_extended_scanner import assess_payload, expected_clock, fetch_payload
from schwab_technical_grades import ALL_FRAMES, sessions_for_day
from schwab_extended_audit import replay_snapshot
from test_schwab_technical_grades import stamp,candle

class ExtendedScannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cutoff=stamp(date(2026,12,28),15,8)
        cls.sessions=sessions_for_day(date(2026,12,28))
        cls.daily={"candles":[candle(stamp(d),100+i*.01) for i,d in enumerate(cls.sessions)]}
        cls.minute={"candles":[candle(t,100+i*.05+(t-start)/1e6)
              for i,(d,(start,end)) in enumerate(list(cls.sessions.items())[-220:])
              for t in range(stamp(d,5),stamp(d,20),300)]}
    def get(self,path,params):
        return self.daily if params["frequencyType"]=="daily" else self.minute
    def test_exact_replay_model(self):
        a=assess_payload("ISRG",self.minute,self.daily,self.cutoff,self.sessions)
        ref=replay_snapshot(self.get,"ISRG",self.cutoff,{})
        self.assertEqual(a["model"],"extended-chart-clock-rfmodel")
        self.assertEqual(a["scoreCount"],8)
        self.assertEqual(a["coverageCount"],8)
        self.assertFalse(a["routingEligible"])
        for f in ALL_FRAMES:
            old=a["frames"][f]
            self.assertEqual(old["score"],ref["frames"][f]["score"])
            self.assertEqual(old["time"],ref["frames"][f]["time"])
    def test_gap_is_not_score_acceptance(self):
        close=stamp(date(2026,12,28),14,30)
        m={"candles":[b for b in self.minute["candles"] if b["datetime"] != close*1000]}
        a=assess_payload("ISRG",m,self.daily,self.cutoff,self.sessions)
        self.assertTrue(a["allEightScores"])
        self.assertFalse(a["frames"]["30M"]["coverageVerified"])
        self.assertFalse(a["allEightCovered"])
        self.assertFalse(a["routingEligible"])
    def test_clock_differs_on_half_hour(self):
        when=stamp(date(2026,12,28),14,45)
        a=assess_payload("ISRG",self.minute,self.daily,when,self.sessions)
        self.assertIn("1H", a["chartClockMismatches"])
        self.assertNotIn("1H", a["strategyClockMismatches"])
        self.assertEqual(a["strategyFrames"]["1H"]["time"],stamp(date(2026,12,28),14,30))
        self.assertEqual(a["strategyFrames"]["1H"]["score"],a["sessionDiagnostics"]["1H"]["score"])
        self.assertTrue(a["strategyFrames"]["1H"]["coverageVerified"])
        self.assertEqual(a["sessionDiagnostics"]["1H"]["time"],stamp(date(2026,12,28),14,30))
        self.assertEqual(a["frames"]["1H"]["time"],stamp(date(2026,12,28),14))
        self.assertEqual(a["frames"]["1H"]["strategyExpectedClose"],stamp(date(2026,12,28),14,30))
        self.assertEqual(expected_clock(self.sessions,14400,stamp(date(2026,12,28),16)),stamp(date(2026,12,28),13))
    def test_one_hour_boundaries_and_missing_data(self):
        day = date(2026,12,28)
        for hour,minute,end_h,end_m in ((14,29,13,30),(14,30,14,30),(15,0,14,30),(15,30,15,30),(16,0,16,0)):
            cutoff=stamp(day,hour,minute)
            result=assess_payload("ISRG",self.minute,self.daily,cutoff,self.sessions)
            r=result["strategyFrames"]["1H"]
            self.assertEqual(r["time"],stamp(day,end_h,end_m))
            self.assertTrue(r["coverageVerified"])
            self.assertNotIn("1H",result["strategyClockMismatches"])
        missing=stamp(day,14,25)*1000
        payload={"candles":[b for b in self.minute["candles"] if b["datetime"]!=missing]}
        result=assess_payload("ISRG",payload,self.daily,self.cutoff,self.sessions)
        self.assertIsNone(result["strategyFrames"]["1H"]["score"])
        self.assertIn("1H",result["strategyClockMismatches"])
        self.assertFalse(result["routingEligible"])
    def test_fetch_has_only_two_market_data_reads(self):
        calls=[]
        fetch_payload(lambda path,p: calls.append((path,p)) or {}, "BRK-B", self.cutoff)
        self.assertEqual(len(calls),2)
        self.assertTrue(all(x[0]=="/marketdata/v1/pricehistory" for x in calls))
        self.assertEqual(calls[0][1]["symbol"],"BRK/B")
        self.assertEqual(calls[0][1]["needExtendedHoursData"],"true")
    def test_missing_everything(self):
        a=assess_payload("ISRG",{"candles":[]},{"candles":[]},self.cutoff,self.sessions)
        self.assertEqual(a["scoreCount"],0)
        self.assertFalse(a["allEightCovered"])
        self.assertFalse(a["routingEligible"])
    def test_scanner_input_contract_rejects_regular_source_and_stale(self):
        from schwab_scanner_inputs import extended_shadow
        p={'symbol':'ISRG','provider':'Schwab','asOf':self.cutoff,'sourceMode':'regular-5m'}
        with self.assertRaises(ValueError):extended_shadow('ISRG',p,self.cutoff)
        p['sourceMode']='extended-5m';p['asOf']=self.cutoff-121
        with self.assertRaises(ValueError):extended_shadow('ISRG',p,self.cutoff)
    def test_pair_ignores_overnight_prices_and_incomplete_hour(self):
        day=date(2026,12,28)
        cut=self.cutoff
        original=assess_payload("ISRG",self.minute,self.daily,cut,self.sessions)
        edits={stamp(day,8),stamp(day,15,5)}
        modified={"candles":[candle(b["datetime"]//1000,800) if b["datetime"]//1000 in edits else b for b in self.minute["candles"]]}
        other=assess_payload("ISRG",modified,self.daily,cut,self.sessions)
        for f,minute in (("30M",stamp(day,15)),("1H",stamp(day,14,30))):
            self.assertNotEqual(original["frames"][f]["score"],other["frames"][f]["score"])
            self.assertEqual(original["sessionDiagnostics"][f],other["sessionDiagnostics"][f])
            self.assertNotEqual(original["frames"][f]["score"],other["frames"][f]["score"])
            self.assertEqual(original["sessionDiagnostics"][f]["time"],minute)
            self.assertTrue(original["sessionDiagnostics"][f]["coverageVerified"])
            self.assertFalse(original["routingEligible"])
    def test_early_close_session_pair(self):
        day=date(2026,12,24)
        result=assess_payload("ISRG",self.minute,self.daily,stamp(day,13,15),self.sessions)
        for f in ("30M","1H"):
            self.assertEqual(result["sessionDiagnostics"][f]["time"],stamp(day,13))
            self.assertEqual(result["sessionDiagnostics"][f]["recent"][-1]["volume"],6000)
        self.assertEqual(result["strategyFrames"]["1H"]["time"],stamp(day,13))
        self.assertTrue(result["strategyFrames"]["1H"]["coverageVerified"])
