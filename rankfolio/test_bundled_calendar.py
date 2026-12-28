import unittest
from datetime import date
from schwab_technical_grades import ALL_FRAMES,sessions_for_day,snapshot
from test_schwab_technical_grades import stamp,candle

class BundledCalendarTests(unittest.TestCase):
    def test_calendar(self):
        sessions=sessions_for_day(date(2026,12,28))
        for d,h in [(date(2026,12,24),13),(date(2026,12,28),16),(date(2026,3,9),16)]:
            self.assertEqual(sessions[d],(stamp(d,9,30),stamp(d,h)))
        self.assertNotIn(date(2026,12,25),sessions)
        self.assertNotIn(date(2025,1,9),sessions)
        with self.assertRaises(ValueError):
            sessions_for_day(date(2031,1,2))
    def test_snapshot_default_calendar(self):
        last=date(2026,12,28)
        now=stamp(last,12,50)
        sessions=sessions_for_day(last)
        daily={'candles':[candle(stamp(d),100+i*.01) for i,d in enumerate(sessions)]}
        minutes={'candles':[candle(t,100+i*.05+(t-start)/1e6)
            for i,(d,(start,end)) in enumerate(list(sessions.items())[-180:])
            for t in range(start,min(end,now),300)]}
        calls=[]
        def get(path,params):
            calls.append(path)
            return daily if params['frequencyType']=='daily' else minutes
        result=snapshot(get,'ISRG',now,compare_tos=True)
        self.assertEqual(set(result['frames']),set(ALL_FRAMES))
        self.assertTrue(all(r['status']=='ready' and r['fresh'] for r in result['frames'].values()))
        self.assertEqual(len(calls),2)
        self.assertFalse(result['routingEligible'])
if __name__=='__main__':unittest.main()
