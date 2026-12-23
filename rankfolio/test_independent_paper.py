import unittest,json,tempfile
from unittest.mock import patch
from datetime import datetime
import independent_paper as m
class Paper(unittest.TestCase):
    def test_devices(self):
        now=int(datetime(2026,12,23,11,tzinfo=m.EASTERN).timestamp())
        d=dict(bar=now-60,asOf=now-5,session='2026-12-23',close=now+900,candidates=[dict(symbol='AAPL',setup='Pullback recovery')])
        with tempfile.TemporaryDirectory() as folder,patch.object(m.push,'DB',folder+'/push.db'),patch.object(m.push,'crypto',return_value=dict(status=201)) as send:
            with m.push.db() as db:
                for i in range(3):
                    db.execute('insert into devices values(?,?,?,?)',(str(i),json.dumps(dict(independentV4=i!=1)),now-100,int(i!=2)))
            m.notify(d,now);m.notify(d,now)
            self.assertEqual(send.call_count,1)
            self.assertIn('AAPL',send.call_args.args[1]['notification']['title'])
            d['candidates'][0]['symbol']='GE'
            m.notify(d,now+920)
            self.assertEqual(send.call_count,1)
    def test_exits(self):
        t=int(datetime(2026,12,23,11,tzinfo=m.EASTERN).timestamp())
        p=dict(entryAt=t,expiry=t+600)
        def run(high,low):
            return m.outcome(p,dict(candles=[dict(datetime=t*1000,open=100,high=high,low=low,close=100)]),t+301)
        self.assertEqual(run(102,98)['reason'],'Stop')
        self.assertEqual(run(102,100)['reason'],'Target')
        self.assertEqual(run(100,100)['status'],'Open')
        p['expiry']=t+300
        self.assertEqual(run(100,100)['reason'],'Time')
