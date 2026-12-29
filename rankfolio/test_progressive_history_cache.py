import unittest
from datetime import date
from progressive_history_cache import DailyCache,cached_daily
from schwab_technical_grades import sessions_for_day, day_of
from test_schwab_technical_grades import stamp,candle

class CacheTests(unittest.TestCase):
    def setUp(self):
        self.cut=stamp(date(2026,12,28),15,8);self.cache=DailyCache();self.calls=[]
        session=sessions_for_day(day_of(self.cut));self.day=max(d for d,(_,e) in session.items() if e<=self.cut)
        self.payload={'candles':[candle(stamp(self.day),100)]}
        self.params=dict(symbol='AAPL',periodType='year',period=20,frequencyType='daily',frequency=1,needExtendedHoursData='false')
    def get(self,path,params):self.calls.append((path,params));return self.payload
    def read(self,owner='owner-a',cut=None):return cached_daily(self.get,owner,self.cut if cut is None else cut,cache=self.cache)('/marketdata/v1/pricehistory',self.params)
    def test_daily_reused_same_close_and_owner(self):
        self.assertEqual(self.read(),self.read(cut=self.cut+900));self.assertEqual(len(self.calls),1)
        self.read(owner='owner-b');self.assertEqual(len(self.calls),2)
    def test_session_close_and_expiry_invalidate(self):
        self.read();self.read(cut=stamp(date(2026,12,28),16,1));self.assertEqual(len(self.calls),2)
        self.read(cut=self.cut-1);self.assertEqual(len(self.calls),3)
    def test_missing_latest_never_cached(self):
        self.payload={'candles':[]};self.read();self.read();self.assertEqual(len(self.calls),2)
    def test_intraday_never_cached(self):
        get=cached_daily(self.get,'owner-a',self.cut,cache=self.cache);p=dict(self.params,frequencyType='minute',frequency=5)
        get('/marketdata/v1/pricehistory',p);get('/marketdata/v1/pricehistory',p);self.assertEqual(len(self.calls),2)
    def test_lru_bound(self):
        cache=DailyCache(limit=100,entries=1);cache.put('a',{'x':1},1);cache.put('b',{'x':2},2)
        self.assertIsNone(cache.get('a',2));self.assertEqual(cache.get('b',2),{'x':2});self.assertLessEqual(cache.size,100)
    def test_cache_hit_telemetry_only_on_real_hit(self):
        hits=[]
        get=cached_daily(self.get,'owner-a',self.cut,cache=self.cache,on_hit=lambda:hits.append(1))
        get('/marketdata/v1/pricehistory',self.params)
        self.assertEqual(hits,[])
        get('/marketdata/v1/pricehistory',self.params)
        self.assertEqual(hits,[1])
        self.assertEqual(len(self.calls),1)
