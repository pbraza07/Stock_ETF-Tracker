import unittest
from datetime import date, datetime, time
from schwab_technical_grades import ET, normalize, intraday_bars, daily_bars, long_bars, period_key
from schwab_extended_scanner import assess_payload
from schwab_coverage_recovery import hourly_candidate,long_candidate
from test_schwab_technical_grades import fixture, candle

def as_payload(rows, start):
    return {"candles":[dict(datetime=start(r[0])*1000,open=r[3],high=r[1],low=r[2],close=r[3],volume=r[4]) for r in rows]}

class Recovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.now,cls.sessions,cls.minute,cls.daily=fixture()

    def test_hourly_alternate_only_when_contiguous_and_matches(self):
        rows=normalize(self.minute,self.now)
        half=intraday_bars(rows,self.sessions,1800,self.now)
        starts={min(t+1800,end):t for start,end in self.sessions.values() for t in range(start,end,1800)}
        wide=as_payload(half,starts.get)
        # Limit the primary history, preserving enough clean overlaps.
        m={"candles":self.minute["candles"][-120:]}
        result=hourly_candidate(m,wide,self.sessions,self.now)
        self.assertTrue(result["coverageVerified"])
        self.assertFalse(result["routingEligible"])
        baseline=assess_payload("TEST",m,self.daily,self.now,self.sessions)
        corrected=assess_payload("TEST",m,self.daily,self.now,self.sessions,wide=wide)
        self.assertEqual(baseline["frames"],corrected["frames"])
        self.assertFalse(baseline["strategyFrames"]["1H"]["coverageVerified"])
        self.assertTrue(corrected["strategyFrames"]["1H"]["coverageVerified"])
        self.assertEqual(corrected["strategyFrames"]["1H"]["score"],result["score"])
        self.assertFalse(corrected["routingEligible"])
        wide["candles"][-3]["volume"]+=1
        self.assertFalse(hourly_candidate(m,wide,self.sessions,self.now)["coverageVerified"])

    def test_native_long_verified_and_current_period_excluded(self):
        for frame in ("1W","1Mo"):
            rows=long_bars(daily_bars(normalize(self.daily,self.now),self.sessions,self.now),self.sessions,frame,self.now)
            data=as_payload(rows,lambda t:t)
            valid=long_candidate(self.daily,data,self.sessions,self.now,frame)
            self.assertTrue(valid["coverageVerified"],valid)
            self.assertFalse(valid["routingEligible"])
            data["candles"][-2]["volume"]+=1
            self.assertFalse(long_candidate(self.daily,data,self.sessions,self.now,frame)["coverageVerified"])

    def test_short_native_never_qualifies(self):
        data={"candles":self.daily["candles"][-10:]}
        self.assertFalse(long_candidate(self.daily,data,self.sessions,self.now,"1Mo")["coverageVerified"])
