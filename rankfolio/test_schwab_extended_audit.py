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
