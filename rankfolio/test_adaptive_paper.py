import json,unittest
from unittest.mock import patch
import adaptive_paper as a
import broker_settings as b
from routing_submission import submit_selected_entry

class Adaptive(unittest.TestCase):
    def setUp(self):
        self.now=1797951600
        self.session=dict(start=self.now-1800,end=self.now+21000)
        self.cfg=dict(paper=True,symbols=['ABC'],sectors=[],sizing_mode='dollars',dollars=1000)
        self.feed=dict(window=self.session,asOf=self.now-6000,missing=[],last='2026-12-21',
                       latest=dict(date='2026-12-21',picks=[dict(symbol='ABC',dailyVol=.02)]))
        self.state={}
    def scan(self,bid=99.99,delay=0):
        q=dict(realtime=True,quote=dict(bidPrice=bid,askPrice=bid+.01,lastPrice=bid,
                 netChange=1,quoteTime=(self.now-delay)*1000))
        a.advance(self.state,self.cfg,self.session,self.feed,{},dict(ABC=q),self.now,lambda *args:True)
        self.state=json.loads(json.dumps(self.state))
    def test_ath_guard_denial(self):
        q=dict(realtime=True,quote=dict(bidPrice=99.99,askPrice=100,lastPrice=100,netChange=1,quoteTime=self.now*1000))
        a.advance(self.state,self.cfg,self.session,self.feed,{},dict(ABC=q),self.now,lambda *args:False)
        self.assertFalse(self.state['positions'])
        self.assertIn('above 85',self.state['watch'][0]['reason'])
    def test_restart_duplicate_exit(self):
        self.scan()
        p=self.state['positions']['ABC']
        self.assertEqual((p['qty'],p['target'],p['buy']['orderType']),(10,103,'MARKET'))
        self.now+=900
        self.scan()
        self.assertEqual(self.state['entered'],['ABC'])
        self.cfg['paper']=False
        self.scan(104)
        self.assertEqual(self.state['wins'],1)
        self.assertAlmostEqual(self.state['realized'],37.96)
        self.cfg['paper']=True
        self.now+=900
        self.scan()
        self.assertFalse(self.state['positions'])
    def test_trailing(self):
        self.scan()
        self.scan(102)
        self.scan(100)
        self.assertEqual(self.state['recent'][0]['reason'],'trailing stop')
    def test_session(self):
        self.scan()
        self.now=self.session['end']-200
        self.scan()
        self.assertEqual(self.state['recent'][0]['reason'],'session exit')
    def test_stale(self):
        self.scan(delay=31)
        self.assertFalse(self.state['positions'])
        self.now+=900
        self.feed['missing']=['2026-12-22']
        self.scan()
        self.assertFalse(self.state['positions'])
    def test_filters(self):
        self.cfg['symbols']=[]
        self.scan()
        self.assertFalse(self.state['positions'])
    def test_live_lock(self):
        with self.assertRaises(ValueError):b.save('a'*64,dict(v41_live=['on']))
        with self.assertRaises(ValueError):submit_selected_entry('a'*64,'test','v41-live','ABC','Tech',1,100,None,103)
    def test_settings(self):
        with patch.object(b,'sql') as sql:
            b.save('a'*64,dict(mode=['shares'],shares=['2'],dollars=['100'],v41_form=['1'],v41_sim=['on']))
            query=sql.call_args.args[0]
            self.assertIn('v4_live_enabled_at,v41_sim,v41_live_enabled_at)',query)
            self.assertIn('NULL,NULL,True,NULL)',query)
            self.assertIn('WHEN TRUE THEN excluded.v41_sim',query)
if __name__=='__main__':unittest.main()


