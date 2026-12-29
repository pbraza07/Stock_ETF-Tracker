import unittest
from sector_snapshot import project,buckets

class SectorTest(unittest.TestCase):
    def test_full_universe(self):
        stocks={str(n):dict(sector='Tech' if n<100 else 'Finance') for n in range(164)}
        groups=buckets(stocks)
        self.assertEqual(list(map(len,groups.values())),[100,64])
        self.assertEqual(set(sum(groups.values(),[])),set(stocks))
    def test_returns(self):
        stocks={'A':dict(date='2026-12-29',price=120,change=-1),'B':dict(date='2026-12-24',price=40,change=2)}
        prices={'A':dict(daily=[[d,100] for d in ['2025-12-29','2025-12-31','2026-11-27','2026-12-21','2026-12-22','2026-12-23','2026-12-24','2026-12-28']],monthly=[[m,80] for m in ['2024-11','2021-11','2016-11']])}
        project(stocks,prices)
        self.assertEqual(stocks['A']['periodReturns'],{'1D':-1,'5D':20,'1M':20,'YTD':20,'1Y':20,'2Y':50,'5Y':50,'10Y':50})
        self.assertEqual(stocks['B']['periodReturns'],{})
    def test_missing(self):
        stocks={'A':dict(date='2026-12-29',price=25,change=0)}
        project(stocks,{})
        self.assertEqual(stocks['A']['periodReturns'],{'1D':0})
