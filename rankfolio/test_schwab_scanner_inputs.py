from unittest import TestCase, main
from test_schwab_technical_grades import fixture
from schwab_scanner_inputs import build, as_payload
from schwab_technical_grades import ALL_FRAMES, calculate

def encode(payload):
    return [[b['datetime']//1000,*[b[k] for k in ('open','high','low','close','volume')]] for b in payload['candles']]

class ScannerTest(TestCase):
    def test_same_eight_scores_as_preview(self):
        now,sessions,m,d=fixture()
        data={'symbol':'MO','provider':'Schwab','asOf':now,'minute':encode(m),'daily':encode(d)}
        got=build('MO',data,now,sessions)
        preview=calculate(m,d,sessions,now)['frames']
        self.assertTrue(got['ready'])
        self.assertEqual(set(got['scores']),set(ALL_FRAMES))
        for f in ALL_FRAMES:
            self.assertEqual(got['scores'][f]['score'],preview[f]['grade']['score'])
            self.assertEqual(got['scores'][f]['time'],preview[f]['grade']['time'])
            self.assertEqual(got['scores'][f]['provider'],'Schwab')
        self.assertEqual(set(got['legacy']),{'15M','1D','1H','1W'})
        from technical_score_v1 import WEIGHTS
        self.assertEqual(WEIGHTS['RSI'],15)
        self.assertEqual(got['scores']['1H']['weights']['RSI'],10)
    def test_tos_model_selects_only_tos_grades_and_preserves_legacy(self):
        now,sessions,m,d=fixture()
        data={'symbol':'MO','provider':'Schwab','asOf':now,'minute':encode(m),'daily':encode(d)}
        original=build('MO',data,now,sessions)
        tos=build('MO',data,now,sessions,model='tos-compatible-rfmodel')
        preview=calculate(m,d,sessions,now,compare_tos=True)
        self.assertEqual(tos['legacy'],original['legacy'])
        self.assertTrue(tos['ready'])
        for f in ALL_FRAMES:
            self.assertEqual(tos['scores'][f]['score'],preview['frames'][f]['tosGrade']['score'])
            self.assertEqual(tos['scores'][f]['model'],'tos-compatible-rfmodel')
        with self.assertRaises(ValueError):build('MO',data,now,sessions,model='unknown')
    def test_gaps_and_stale_inputs(self):
        now,sessions,m,d=fixture()
        data={'symbol':'MO','provider':'Schwab','asOf':now,'minute':encode(m)[:-20],'daily':encode(d)}
        got=build('MO',data,now,sessions)
        self.assertFalse(got['ready'])
        self.assertNotIn('5M',got['scores'])
        self.assertNotIn('15M',got['scores'])
        data['asOf']=now-121
        with self.assertRaises(ValueError):build('MO',data,now,sessions)
    def test_reject_wrong_source(self):
        with self.assertRaises(ValueError):build('MO',{'provider':'Yahoo','symbol':'MO'},100)

if __name__=='__main__':main()
