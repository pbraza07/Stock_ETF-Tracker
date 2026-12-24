import json
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

# Import only notification code; the trade worker is not involved.
sys.modules.setdefault('technical_score',types.SimpleNamespace(SCORE_FRAMES=('1H','1D','1W')))
sys.modules.setdefault('trade_signals',types.SimpleNamespace(FRAMES=('1H','1D','1W')))
import push_registry as push

OPEN=1798122600
GE=dict(id='entry-confirmed/GE/1798037100',symbol='GE',cohort='live',
        strategyVersion='V2',status='open',publishedAt=1798060102,entryAt=OPEN,
        entryPrice=356.29998779296875,profitExitPrice=360.2230306800739,target=355.34)

class Alerts(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.patch=patch.object(push,'DB',os.path.join(self.directory.name,'devices.sqlite'))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.rows=[('enabled',json.dumps({}),OPEN-90000,1),('disabled',json.dumps({}),OPEN-90000,0),('new',json.dumps({}),OPEN+1,0)]
        with push.db() as con:con.executemany('insert into devices values (?,?,?,?)',self.rows)

    def test_open_after_previous_day_publication(self):
        performance={'rows':[GE,dict(GE,cohort='comparison'),dict(GE,cohort='historical'),dict(GE,status='pending'),dict(GE,status='skippedOpen')]}
        [(stamp,msg)]=push.modeled_open_notifications(performance,OPEN+1800)
        self.assertEqual(stamp,OPEN)
        self.assertEqual(msg['title'],'GE · V2 modeled trade opened')
        self.assertIn('$356.30',msg['body'])
        self.assertIn('$360.22',msg['body'])
        self.assertNotIn('$355.34',msg['body'])
        self.assertIn('Not a verified Schwab fill',msg['body'])
        self.assertEqual(push.modeled_open_notifications(performance,OPEN-1),[])
        self.assertEqual(push.modeled_open_notifications(performance,OPEN+86400),[])

    def test_v1_closed_and_missing_inputs(self):
        rows=[dict(GE,cohort='v1-live',strategyVersion='V1',status='target'),
              dict(GE,entryPrice=None),dict(GE,entryAt=None),dict(GE,entryPrice=True)]
        [(stamp,msg)]=push.modeled_open_notifications({'rows':rows},OPEN+1800)
        self.assertIn('V1',msg['title'])
        self.assertIn('subsequently hit',msg['body'])

    def test_same_day_reregistration_catches_up(self):
        with patch.object(push,'deliver') as send:
            push.deliver_modeled_openings([('new',json.dumps({}),OPEN+1,1)],{'rows':[GE]},OPEN+1800)
            self.assertEqual(send.call_count,1)
            self.assertEqual(send.call_args.args[2]['symbol'],'GE')

    def test_retry_dedup_and_checkpoint(self):
        calls=[]
        def crypto(op,arg):
            if op=='send':
                calls.append(arg['notification'])
                return {'status':503 if len(calls)==1 else 201}
            if op=='seal':return arg
            if op=='open':return arg
            raise AssertionError(op)
        with patch.object(push,'crypto',crypto),patch.object(push,'modeled_open_feed',lambda:{'rows':[GE]}),patch.object(push.time,'time',lambda:OPEN+1800):
            push.deliver_modeled_openings(self.rows,{'rows':[GE]},OPEN+1800)
            push.deliver_modeled_openings(self.rows,{'rows':[GE]},OPEN+1800)
            push.deliver_modeled_openings(self.rows,{'rows':[GE]},OPEN+1800)
            self.assertEqual(len(calls),2)
            checkpoint=push.checkpoint({},[])
            self.assertEqual(len(checkpoint['digests']),1)
            self.assertTrue(checkpoint['digests'][0][1].startswith('modeled-open/'))
            os.remove(push.DB)
            push.checkpoint(checkpoint,[])
            self.assertEqual(len(calls),2)

if __name__=='__main__':unittest.main()
