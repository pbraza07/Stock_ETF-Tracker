import unittest
from datetime import date,timedelta
from schwab_extended_audit import extended_snapshot
from schwab_technical_grades import FRAMES,ET,sessions_for_day
from test_schwab_technical_grades import stamp,candle

class ExtendedAuditTests(unittest.TestCase):
    def test_one_explicit_data_call_and_actual_sparse_records(self):
        day=date(2026,12,28);now=stamp(day,15,55);calls=[]
        sessions=sessions_for_day(day)
        data=[]
        for i,(d,(start,end)) in enumerate(list(sessions.items())[-220:]):
            for t in range(stamp(d,5),min(stamp(d,20),now),300):
                data.append(candle(t,100+i/10+(t-start)/1e6))
        # A genuine Sunday record is kept, not filled into artificial bars.
        sunday=day-timedelta(days=1);data.append(candle(stamp(sunday,11),111))
        def get(path,params):
            calls.append((path,params));return {'candles':data}
        r=extended_snapshot(get,'ISRG',now)
        self.assertEqual(len(calls),1);self.assertEqual(calls[0][0],'/marketdata/v1/pricehistory')
        self.assertEqual(calls[0][1]['needExtendedHoursData'],'true')
        self.assertFalse(r['routingEligible']);self.assertFalse(r['nativeTosVerified'])
        self.assertEqual(set(r['frames']),set(FRAMES))
        for frame in r['frames'].values():
            self.assertFalse(frame['routingEligible']);self.assertEqual(frame['status'],'research-only')
            self.assertIsNotNone(frame['score']);self.assertLessEqual(frame['time'],now)
            self.assertGreater(frame['outsideSessionRecords'],0)
    def test_empty_history_never_invents_score(self):
        r=extended_snapshot(lambda *_:{'candles':[]},'ISRG',stamp(date(2026,12,28),15,55))
        self.assertTrue(all(v is None for v in r['frames'].values()))
        self.assertFalse(r['routingEligible'])

if __name__=='__main__':unittest.main()

class ReplayAuditTests(unittest.TestCase):
    def test_historical_cutoff_and_all_eight(self):
        from schwab_extended_audit import replay_snapshot
        from schwab_technical_grades import ALL_FRAMES
        day=date(2026,12,28);asof=stamp(day,15,8)
        sessions=sessions_for_day(day);calls=[]
        daily={'candles':[candle(stamp(d),100+i*.01) for i,d in enumerate(sessions)]}
        intraday={'candles':[candle(t,100+i*.05+(t-start)/1e6)
          for i,(d,(start,end)) in enumerate(list(sessions.items())[-220:])
          for t in range(stamp(d,5),stamp(d,20),300)]}
        def get(path,params):
            calls.append((path,params));return daily if params['frequencyType']=='daily' else intraday
        r=replay_snapshot(get,'ISRG',asof,dict.fromkeys(ALL_FRAMES,50))
        self.assertEqual(len(calls),2);self.assertEqual(calls[0][1]['endDate'],asof*1000)
        self.assertEqual(set(r['frames']),set(ALL_FRAMES))
        self.assertEqual(r['comparisonCount'],8);self.assertFalse(r['routingEligible']);self.assertFalse(r['nativeTosVerified'])
        for frame in r['frames'].values():
            self.assertFalse(frame['routingEligible']);self.assertLessEqual(frame['time'],asof)
            self.assertEqual(frame['referenceGap'],round(frame['score']-50,2))
        self.assertEqual(r['frames']['5M']['time'],stamp(day,15,5))
        self.assertEqual(r['frames']['1H']['time'],stamp(day,15))
        self.assertEqual(r['frames']['4H']['time'],stamp(day,13))
        self.assertEqual(r['frames']['1D']['time'],stamp(date(2026,12,24),13))
    def test_validate_reference(self):
        from schwab_extended_audit import parse_reference
        from schwab_technical_grades import ALL_FRAMES
        now=stamp(date(2026,12,28),16,0)
        t,g=parse_reference('2026-12-28T15:08',[50]*8,now)
        self.assertEqual(t,stamp(date(2026,12,28),15,8));self.assertEqual(set(g),set(ALL_FRAMES))
        for when,grades in [('2026-12-28T17:00',[50]*8),('2026-12-10T15:00',[50]*8),('2026-12-28T15:08',[101]*8),('2026-12-28T15:08',[50]*7)]:
            with self.assertRaises(ValueError):parse_reference(when,grades,now)
