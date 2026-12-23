import unittest
from unittest.mock import patch
import classic_paper as c, v3_scorecard as card, broker_settings as b

class Classic(unittest.TestCase):
    def setUp(self):
        self.cfg=dict(v1=500,v2=500,symbols=[],sectors=['Tech'])
        self.p=dict(id='x',symbol='ABC',publishedAt=910,entryRules='three-frame-v1',cohort='v1-live',invalidation=98)
    def pick(self):
        return c.candidate(self.p,self.cfg,dict(start=400,end=2000),920,{'ABC':'Tech'})
    def test_versions(self):
        a=self.pick()
        self.assertEqual(a['entryAt'],1200)
        self.cfg['v1']=None
        self.assertIsNone(self.pick())
        self.p.update(cohort='live',entryRules='six-frame-v2')
        d=self.pick()
        self.assertNotEqual(a['id'],d['id'])
        self.cfg['v2']=915
        self.assertIsNone(self.pick())
    def test_filter(self):
        self.cfg['sectors']=[]
        self.assertIsNone(self.pick())
        self.cfg['symbols']=['ABC']
        self.assertIsNotNone(self.pick())
        self.p['modeledReplay']=True
        self.assertIsNone(self.pick())
    def test_private(self):
        item=dict(version='V1',payload=self.pick(),outcome=dict(entry=10,entryAt=1200))
        with patch.object(card,'rows',side_effect=[[],[],[],[dict(v1=True,v2=False)],[item]]),patch.object(card,'sql',return_value='off'):
            result=card.snapshot('a'*64)
            self.assertEqual(result['v1']['rows'][0]['cohort'],'v1-paper')
            self.assertFalse(result['v2']['rows'])
    def test_paper_only(self):
        with patch.object(b,'sql') as db:
            b.save('a'*64,dict(mode=['shares'],shares=['1'],dollars=['1000'],paper12_form=['1'],v2_sim=['on']))
            self.assertIn('ARRAY[]::text[],NULL,NULL,now(),NULL',db.call_args.args[0])
        with patch.object(c,'sql') as db:
            c.stage('a'*64,self.pick())
            self.assertNotIn('routing_intent',db.call_args.args[0])
