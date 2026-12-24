import unittest
from datetime import datetime,timezone
from ath_guard import grade,permitted,signal_allowed,entry_gate,observed_high,evidence,WEIGHTS,EASTERN,current_grade
class AllTimeHigh(unittest.TestCase):
    def setUp(self):
        self.now=int(datetime(2026,12,24,15,0,tzinfo=timezone.utc).timestamp())
        self.day=datetime.fromtimestamp(self.now,EASTERN).date()
    def test_boundaries(self):
        for v in (None,84.99,85,85.0):
            self.assertFalse(permitted(100,100,v))
            self.assertFalse(permitted(101,100,v))
        for v in (85.0001,86,100):self.assertTrue(permitted(100,100,v))
        self.assertTrue(permitted(99.99,100,None))
        self.assertFalse(permitted(100,None,85))
        self.assertTrue(permitted(100,None,86))
        self.assertFalse(permitted(100.0,100.000001,85))
    def test_scores(self):
        for version in ('V1','V2','V3','V4','V4.1'):
            scores={f:85 for f in WEIGHTS}
            self.assertEqual(grade(scores,version),85)
            scores['1H']=86
            self.assertGreater(grade(scores,version),85)
            del scores['1D']
            self.assertIsNone(grade(scores,version))
    def test_fresh_gate(self):
        for version in ('V1','V2','V3','V4','V4.1'):
            p=dict(scores={f:86 for f in WEIGHTS},athGuard=dict(version=1,day=str(self.day),asOf=self.now,priorHigh=100,technicalGrade=86))
            self.assertTrue(signal_allowed(p,100,self.now,version))
            self.assertFalse(signal_allowed(p,100,self.now+901,version))
            self.assertTrue(signal_allowed(p,99,self.now+901,version))
            p['athGuard']['technicalGrade']=90
            self.assertFalse(signal_allowed(p,100,self.now,version))
    def test_prior_day_excludes_current(self):
        raw=dict(timestamp=[self.now-86400,self.now],indicators={'quote':[{'high':[90,200]}]})
        self.assertEqual(observed_high(raw,self.day),90)
        # Current month's partial bar must not be treated as a previous record.
        monthly=dict(timestamp=[int(datetime(2026,11,1,tzinfo=timezone.utc).timestamp()),int(datetime(2026,12,1,tzinfo=timezone.utc).timestamp())],
                         indicators={'quote':[{'high':[100,200]}]})
        self.assertEqual(observed_high(monthly,self.day,True),100)
        def chart(symbol,interval,period,bucket):return monthly if interval=='1mo' else raw
        self.assertTrue(entry_gate(chart,'TEST',99,self.now,{},'V2'))
        self.assertFalse(entry_gate(chart,'TEST',100,self.now,{},'V2'))
    def test_current_grade(self):
        r={f:dict(score=86,time=self.now) for f in WEIGHTS}
        r['15M']['entry']=dict(time=self.now,expires=self.now+900,expected={f:self.now for f in WEIGHTS})
        self.assertEqual(current_grade(r,self.now),86)
        r['1H']['time']-=1
        self.assertIsNone(current_grade(r,self.now))
if __name__=='__main__':unittest.main()
