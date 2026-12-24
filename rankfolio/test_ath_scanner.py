import unittest
from unittest.mock import patch
from datetime import datetime,timezone
import entry_setup as v2,entry_setup_v1 as v1
from entry_performance import update_row
from ath_guard import WEIGHTS,EASTERN
class Scanner(unittest.TestCase):
    def setUp(self):
        self.now=int(datetime(2026,12,24,15,0,tzinfo=timezone.utc).timestamp())
    def test_confirmed_breakout_all_versions(self):
        for mod in (v1,v2):
            readings={f:dict(score=85,time=self.now) for f in WEIGHTS}
            ctx=dict(time=self.now,expires=self.now+900,expected={f:self.now for f in WEIGHTS},
                level=99,close=100,trigger=dict(close=100,level=99,time=self.now))
            readings['15M']['entry']=ctx
            ctx['athGuard']=dict(priorHigh=100,technicalGrade=85)
            self.assertIsNone(mod.confirmed_breakout(readings,self.now))
            ctx['athGuard']['technicalGrade']=85.01
            self.assertIsNotNone(mod.confirmed_breakout(readings,self.now))
            ctx['athGuard'].update(priorHigh=105,technicalGrade=None)
            self.assertIsNotNone(mod.confirmed_breakout(readings,self.now))
    def test_pending_fill_block_preserve_open(self):
        now=self.now
        r=dict(id='x',cohort='live',status='pending',publishedAt=now-1,entryAt=now,
             scores={f:85 for f in WEIGHTS},athGuard=dict(version=1,day=str(datetime.fromtimestamp(now,EASTERN).date()),asOf=now-1,priorHigh=100,technicalGrade=85),invalidation=99)
        bars={now:(100,101,99,100)}
        with patch('entry_performance.session_bounds',return_value=[(now,now+300)]):
            self.assertEqual(update_row(r,bars,now+300)['status'],'noTrade')
            r.update(status='open',entryPrice=100,profitExitPrice=110)
            self.assertEqual(update_row(r,bars,now+300)['status'],'open')
if __name__=='__main__':unittest.main()
