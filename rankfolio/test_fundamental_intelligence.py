import unittest
import types
from unittest.mock import patch
import sys
import math

with patch.dict(sys.modules,{'schwab_card_quotes':types.SimpleNamespace(ORIGIN='test',STOCK=__import__('re').compile(r'[A-Z-]+'),quote_owner=None,reply=None,ERRORS=(ValueError,))}):
    import fundamental_intelligence as fig

class GradeTests(unittest.TestCase):
    def setUp(self):
        self.now=1800000000000
        self.stocks={f'T{chr(65+i)}':dict(sector='Technology',price=100,dividend=dict(status='reported',trailingCash=1)) for i in range(7)}
        self.records={}
        for i,s in enumerate(self.stocks):
            fields={k:float(i+10) for rows in fig.GROUPS.values() for k,w in rows}
            for k in fig.LOWER:fields[k]=float(20-i)
            fields.update(eps=2+i,dividendAmount=1,dividendYield=1+i)
            self.records[s]=dict(fields=fields,fieldTimes={k:self.now for k in fields},checkedAt=self.now)
    def grades(self):return fig.calculate(self.stocks,self.records,self.now)
    def test_weights_and_ranking(self):
        self.assertEqual(sum(w for rows in fig.GROUPS.values() for k,w in rows),100)
        g=self.grades()
        self.assertEqual(g['TA']['coverage'],100)
        self.assertGreater(g['TG']['score'],g['TA']['score'])
        self.assertEqual(len(g['TA']['checks']),17)
    def test_missing_core_and_stale(self):
        self.records['TA']['fieldTimes']['eps']=self.now-fig.MAX_INPUT_AGE-1
        g=self.grades()['TA']
        self.assertIsNone(g['score']);self.assertIsNotNone(g['provisional'])
    def test_sector_and_peers(self):
        self.stocks['TA']['sector']='Finance'
        self.stocks['TB']['sector']='Unknown'
        self.stocks['TC']['sector']='Utilities'
        g=self.grades()
        self.assertEqual(g['TA']['grade'],'Sector model unavailable')
        self.assertEqual(g['TB']['grade'],'Sector model unavailable')
        self.assertIsNone(g['TC']['score'])
    def test_nonpayer_and_losses(self):
        self.stocks['TA']['dividend']={'status':'none'}
        self.records['TA']['fields']['dividendYield']=0
        self.records['TB']['fields']['eps']=-1
        g=self.grades()
        self.assertEqual(g['TA']['coverage'],100)
        self.assertTrue(all(c['state']=='Not applicable' for c in g['TA']['checks'][-2:]))
        self.assertEqual(next(c for c in g['TB']['checks'] if c['key']=='peRatio')['score'],0)
    def test_grading_threshold(self):
        self.assertEqual([fig.label(x) for x in (90,80,70,60,45,44,None)],['A+','A','B','C','D','F','Insufficient data'])

if __name__=='__main__':unittest.main()
