import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from progressive_schwab import select
from schwab_extended_scanner import MODEL, STRATEGY_4H_MODEL, expected_clock, assess_payload
from schwab_technical_grades import sessions_for_day, day_of, expected_series
from test_schwab_technical_grades import candle

class FourHourTests(unittest.TestCase):
    def setUp(self):
        self.now=int(datetime(2026,12,29,12,24,tzinfo=ZoneInfo('America/New_York')).timestamp())
        self.sessions=sessions_for_day(day_of(self.now))
        self.end=expected_series(self.sessions,self.now)['4H'][-1]
        self.chart=expected_clock(self.sessions,14400,self.now)
        self.assertNotEqual(self.end,self.chart)
    def test_native_chart_grade_is_not_relabeled(self):
        row=dict(model=STRATEGY_4H_MODEL,score=60,time=self.end,expectedClose=self.end,fresh=True,coverageVerified=True,bars=250)
        assessment=dict(symbol='IBM',provider='Schwab',model=MODEL,routingEligible=False,asOf=self.now,
            frames={'4H':dict(row,time=self.chart,expectedClose=self.chart,score=85)},strategyFrames={'4H':row})
        r=select('IBM',assessment,self.now,self.sessions,{'IBM':{'4H':True}})
        self.assertEqual(r['frames']['4H']['score'],60)
        self.assertEqual(r['frames']['4H']['time'],self.end)
        self.assertTrue(r['frames']['4H']['chartClockCompatibleWithStrategy'])
        self.assertFalse(r['routingEligible'])
        for bad in (dict(row,time=self.chart),dict(row,bars=199),dict(row,fresh=False),dict(row,model=MODEL)):
            assessment['strategyFrames']['4H']=bad
            result=select('IBM',assessment,self.now,self.sessions,{'IBM':{'4H':True}})
            self.assertTrue(result['frames']['4H']['keepPublishedGrade'])
    def test_real_aggregation_separates_clock_and_regular(self):
        # Synthetic complete source candles; no provider or trading connection.
        days=sorted((d,st,en) for d,(st,en) in self.sessions.items() if en<=self.now)[-115:]
        records=[candle(t,100+idx*.01) for idx,(_,st,en) in enumerate(days) for t in range(st,en,300)]
        r=assess_payload('IBM',{'candles':records},{'candles':[]},self.now,self.sessions)
        f=r['strategyFrames']['4H']
        self.assertTrue(f['coverageVerified'])
        self.assertEqual(f['time'],self.end)
        self.assertEqual(f['model'],STRATEGY_4H_MODEL)
        self.assertNotEqual(r['frames']['4H']['time'],f['time'])
        self.assertFalse(r['routingEligible'])

    def test_new_symbol_research_does_not_unlock_grades(self):
        from progressive_schwab import research_universe
        self.assertIn('MPC',research_universe())
        row=dict(model=STRATEGY_4H_MODEL,score=70,time=self.end,expectedClose=self.end,fresh=True,coverageVerified=True,bars=250)
        assessment=dict(symbol='MPC',provider='Schwab',model=MODEL,routingEligible=False,asOf=self.now,
            frames={},strategyFrames={'4H':row})
        r=select('MPC',assessment,self.now,self.sessions,{})
        self.assertTrue(r['frames']['4H']['currentDataVerified'])
        self.assertTrue(r['frames']['4H']['keepPublishedGrade'])
        self.assertIsNone(r['frames']['4H']['score'])
        self.assertFalse(r['routingEligible'])
