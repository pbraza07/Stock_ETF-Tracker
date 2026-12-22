import unittest
from unittest.mock import patch
import broker_settings
from v3_forward import base_score, quote_score, WEIGHTS, stage

class ForwardV3(unittest.TestCase):
    def readings(self, now=9000):
        r={f:dict(score=90,time=now) for f in WEIGHTS}
        r['15M']['components']={'Relative volume':90}
        r['15M']['entry']={'time':now,'expected':{f:now for f in WEIGHTS},'expires':now+900,'level':95,
                          'entryChecks':{'market':{'SPY':True,'QQQ':True,'XLK':True},'sectorETF':'XLK','atrPct':2,'roomPct':2}}
        return r
    def test_formula_and_freshness(self):
        r=self.readings()
        bar,base,level=base_score(r,9001)
        self.assertEqual((bar,base,level),(9000,84,95))
        q={'realtime':True,'quote':{'bidPrice':100,'askPrice':100,'quoteTime':9001000,'lastPrice':100}}
        self.assertEqual(quote_score(q,9001,base),(94,100,9001000))
        self.assertIsNone(quote_score(q,9200,base))
        q['realtime']=False
        self.assertIsNone(quote_score(q,9001,base))
        self.assertIsNone(base_score(r,9900))
        r['1H']['time']=8999
        self.assertIsNone(base_score(r,9001))
    def test_live_opt_in_ack(self):
        fields={'mode':['shares'],'shares':['1'],'dollars':['10000'],'version':['V2'],'v3_live':['on']}
        with patch.object(broker_settings,'settings',return_value={'v3_live':False}),patch.object(broker_settings,'sql') as db:
            with self.assertRaises(ValueError):
                broker_settings.save('a'*64,fields)
            db.assert_not_called()
            fields['v3_ack']=['on']
            broker_settings.save('a'*64,fields)
            self.assertIn('v3_live_enabled_at',db.call_args.args[0])
            self.assertIn('NULL,NULL,now()',db.call_args.args[0])
    def test_stage_owner_and_opt_in(self):
        with patch('v3_forward.sql',return_value='0') as db:
            stage('a'*64,[])
            db.assert_not_called()
            stage('a'*64,[{'symbol':'AAPL'}])
            query=db.call_args.args[0]
            for fragment in ('FOR UPDATE OF s','v3_sim_enabled_at','v3_live_enabled_at','greatest(c.enabled_at,c.v3_live_enabled_at)','m.epoch IS NOT NULL','old.bar_at<i.bar','ON CONFLICT DO NOTHING','ownerId'):
                self.assertIn(fragment,query)

if __name__=='__main__':
    unittest.main()
