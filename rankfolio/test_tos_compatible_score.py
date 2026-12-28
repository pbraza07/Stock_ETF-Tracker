from unittest import TestCase, main
from test_schwab_technical_grades import fixture,candle
from schwab_technical_grades import ALL_FRAMES,calculate,snapshot
from tos_compatible_score import score_tos,wilders_sma_seed,ema400,tos_round

class TosParityTest(TestCase):
    def test_sma_seed_and_wilder_recursion(self):
        x=wilders_sma_seed([1,2,3,4,5],3)
        self.assertEqual(x[:3],[None,None,2])
        self.assertAlmostEqual(x[3],8/3)
        self.assertAlmostEqual(x[4],31/9)
    def test_ema_400_independent_of_earlier_prices(self):
        prices=list(range(1,401))
        self.assertEqual(ema400([9000]*30+prices,200),ema400(prices,200))
    def test_flat_series_and_missing_volume(self):
        # Flat series has neutral components except unlimited overhead room.
        bars=[(i,100,100,100,None) for i in range(400)]
        g=score_tos(bars)
        self.assertEqual(g['components']['RSI'],50)
        self.assertEqual(g['components']['Relative volume'],50)
        self.assertEqual(g['components']['Room to resistance'],100)
        self.assertEqual(g['score'],57.5)
        self.assertFalse(g['volumeAvailable'])
    def test_eight_frames_same_closes_and_original_grade(self):
        now,sessions,m,d=fixture()
        old=calculate(m,d,sessions,now)
        new=calculate(m,d,sessions,now,compare_tos=True)
        self.assertFalse(new['routingEligible'])
        self.assertFalse(new['tosComparison']['nativeTosVerified'])
        self.assertEqual(set(new['frames']),set(ALL_FRAMES))
        for frame in ALL_FRAMES:
            old_g=old['frames'][frame]
            new_g=new['frames'][frame]
            self.assertEqual(new_g['grade'],old_g['grade'])
            self.assertTrue(new_g['fresh'])
            self.assertEqual(new_g['tosGrade']['time'],old_g['grade']['time'])
            self.assertTrue(0<=new_g['tosGrade']['score']<=100)
            self.assertAlmostEqual(new_g['tosDelta'],round(new_g['tosGrade']['score']-old_g['grade']['score'],2))
    def test_no_tos_score_for_stale_or_missing(self):
        now,sessions,m,d=fixture()
        m['candles'].pop()
        v=calculate(m,d,sessions,now,compare_tos=True)
        self.assertIsNone(v['frames']['5M']['tosGrade'])
        self.assertFalse(v['routingEligible'])
    def test_no_extra_provider_calls(self):
        now,sessions,m,d=fixture();calls=[]
        def get(path,params):
            calls.append((path,params['frequency']))
            return d if params['frequencyType']=='daily' else m
        result=snapshot(get,'NVDA',now,sessions,compare_tos=True)
        self.assertEqual(calls,[('/marketdata/v1/pricehistory',5),('/marketdata/v1/pricehistory',1)])
        self.assertTrue(all(result['frames'][f]['tosGrade'] for f in ALL_FRAMES))
    def test_no_unfinished_bar(self):
        now,sessions,m,d=fixture()
        original=calculate(m,d,sessions,now,compare_tos=True)['frames']['5M']['tosGrade']
        m['candles'].append(candle(now,999))
        self.assertEqual(calculate(m,d,sessions,now,compare_tos=True)['frames']['5M']['tosGrade'],original)
    def test_short_history(self):
        self.assertIsNone(score_tos([(i,100,99,99.5,12) for i in range(199)]))

if __name__=='__main__':main()
