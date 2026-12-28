import unittest
from datetime import date, datetime, timedelta, time as clock
from schwab_technical_grades import ET, ALL_FRAMES, calculate, intraday_bars, normalize, snapshot, score_bars

def stamp(day,hour=0,minute=0):
    return int(datetime.combine(day,clock(hour,minute),ET).timestamp())
def candle(t,p):
    return dict(datetime=t*1000,open=p,high=p+1,low=p-1,close=p+.2,volume=1000)
def fixture():
    # Synthetic full history; no network, credentials, database, or trades.
    first=date(2005,1,3);last=date(2026,12,28)
    days=[first+timedelta(days=i) for i in range((last-first).days+1)
          if (first+timedelta(days=i)).weekday()<5]
    sessions={d:(stamp(d,9,30),stamp(d,13 if d==date(2026,12,24) else 16)) for d in days}
    now=stamp(last,12,50)
    dailies=[candle(stamp(d),100+i*.01) for i,d in enumerate(days)]
    minutes=[candle(t,100+i*.05+(t-start)/1e6) for i,(d,(start,end)) in enumerate(list(sessions.items())[-180:])
             for t in range(start,min(end,now),300)]
    return now,sessions,{"candles":minutes},{"candles":dailies}
class Tests(unittest.TestCase):
    def test_eight_frames_and_freshness(self):
        now,sessions,m,d=fixture()
        result=calculate(m,d,sessions,now)
        self.assertEqual(set(result["frames"]),set(ALL_FRAMES))
        self.assertFalse(result["routingEligible"])
        self.assertTrue(all(r["status"]=="ready" and r["fresh"] and r["grade"]["weights"]["RSI"]==10
                            for r in result["frames"].values()))
        self.assertEqual(result["frames"]["5M"]["time"],now)
    def test_gap_rejects_incomplete(self):
        now,sessions,m,d=fixture()
        m["candles"].pop()
        r=calculate(m,d,sessions,now)["frames"]["5M"]
        self.assertFalse(r["fresh"]);self.assertIsNone(r["grade"])
    def test_historical_gap_blocks_grade_even_when_latest_fresh(self):
        now,sessions,m,d=fixture()
        del m["candles"][-50]
        r=calculate(m,d,sessions,now)["frames"]["5M"]
        self.assertTrue(r["fresh"]);self.assertLess(r["contiguousBarCount"],200);self.assertIsNone(r["grade"])
    def test_early_close_and_partial_candle(self):
        day=date(2026,12,24);start,end=stamp(day,9,30),stamp(day,13)
        rows=normalize({"candles":[candle(t,100) for t in range(start,end,300)]},end)
        self.assertEqual(intraday_bars(rows,{day:(start,end)},14400,end)[-1][0],end)
        self.assertEqual(intraday_bars(rows,{day:(start,end)},14400,end-1),[])
    def test_short_history(self):
        now,sessions,m,d=fixture()
        r=calculate({"candles":m["candles"][-20:]}, {"candles":d["candles"][-20:]},sessions,now)
        self.assertTrue(all(x["grade"] is None for x in r["frames"].values()))
    def test_longer_30m_history_recovers_4h_without_splicing(self):
        now,sessions,m,d=fixture()
        full=normalize(m,now)
        grouped=intraday_bars(full,sessions,1800,now)
        # Convert synthetic completed 30m bars back to provider start stamps.
        starts={}
        for start,end in sessions.values():
            for t in range(start,end,1800):
                starts[min(t+1800,end)]=t
        wide={"candles":[dict(datetime=starts[r[0]]*1000,open=r[3],high=r[1],low=r[2],close=r[3],volume=r[4]) for r in grouped]}
        limited={"candles":m["candles"][-3000:]}
        r=calculate(limited,d,sessions,now,wide)["frames"]["4H"]
        self.assertEqual(r["status"],"ready");self.assertEqual(r["sourceResolution"],"30m")
        self.assertGreaterEqual(r["contiguousBarCount"],200)
        # A discrepant provider overlap must not qualify.
        for c in wide["candles"][-13:]:c["volume"]+=1
        r=calculate(limited,d,sessions,now,wide)["frames"]["4H"]
        self.assertIsNone(r["grade"])
    def test_coverage_fallback_uses_only_three_marketdata_calls(self):
        now,sessions,m,d=fixture();calls=[]
        def get(path,params):
            calls.append((path,params['frequency']))
            if params['frequencyType']=="daily":return d
            return {"candles":m["candles"][-100:]} if params["frequency"]==5 else {"candles":[]}
        result=snapshot(get,"MO",now,sessions)
        self.assertEqual([f for _,f in calls],[5,1,30])
        self.assertTrue(all(path=="/marketdata/v1/pricehistory" for path,_ in calls))
        self.assertIsNone(result["frames"]["4H"]["grade"]);self.assertFalse(result["routingEligible"])
    def test_only_two_marketdata_calls(self):
        now,sessions,m,d=fixture();calls=[]
        def get(path,params):
            calls.append((path,params));return m if params["frequencyType"]=="minute" else d
        r=snapshot(get,"MO",now,sessions)
        self.assertEqual([x[0] for x in calls],["/marketdata/v1/pricehistory"]*2)
        self.assertTrue(all(x[1]["needExtendedHoursData"]=="false" for x in calls))
        self.assertFalse(r["routingEligible"])
if __name__=="__main__":unittest.main()

