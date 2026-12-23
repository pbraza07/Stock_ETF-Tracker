import unittest
from unittest.mock import patch
import v3_scorecard as v

class PrivateScorecard(unittest.TestCase):
    def record(self, outcome=None):
        return {'payload':{'symbol':'AAPL','barAt':1000,'publishedAt':1002,'score':83,'scores':{'1H':85},
                           'id':'v3-paper/private-owner/AAPL/1000','ownerId':'secret'},'outcome':outcome}
    def test_pending(self):
        row=v.scorecard_row(self.record())
        self.assertEqual(row['status'],'pending')
        self.assertIsNone(row['entryPrice'])
        self.assertNotIn('private-owner',str(row))
        self.assertNotIn('secret',str(row))
    def test_open_and_target(self):
        o={'entry':100,'entryAt':1200,'target':101.5,'markAt':1500,'markPrice':99,'netReturn':-1.1,'strategy':'daily'}
        row=v.scorecard_row(self.record(o))
        self.assertEqual((row['status'],row['netReturn'],row['profitExitPrice']),('open',-1.1,101.5))
        o.update(exitAt=1800,exitPrice=101.5,netReturn=1.4)
        self.assertEqual(v.scorecard_row(self.record(o))['status'],'target')
        o.update(reason='bar-gap')
        row=v.scorecard_row(self.record(o))
        self.assertEqual(row['status'],'open')
        self.assertIsNone(row['netReturn'])
    def test_owner_filter(self):
        with patch.object(v,'rows',side_effect=[[self.record()],[],[],[dict(v1=False,v2=True)],[]]) as db,patch.object(v,'sql',return_value='on'):
            result=v.snapshot('a'*64)
            self.assertTrue(result['enabled'])
            self.assertIn("WHERE owner_id='"+'a'*64+"'",db.call_args.args[0])

if __name__=='__main__': unittest.main()
