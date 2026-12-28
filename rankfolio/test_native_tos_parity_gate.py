import unittest
from native_tos_parity_gate import audit,FRAMES
class GateTests(unittest.TestCase):
    def fixture(self):
        native={'symbol':'MO','session':'regular','aggregation':'market-open',
            'frames':{f:{'score':70.0,'closeTime':100} for f in FRAMES}}
        preview={'symbol':'MO','provider':'Schwab','routingEligible':False,
            'tosComparison':{'model':'tos-compatible-rfmodel','routingEligible':False},
            'frames':{f:{'provider':'Schwab','fresh':True,'status':'ready','contiguousBarCount':200,
                'time':100,'expectedClose':100,'tosGrade':{'score':70.1,'time':100}} for f in FRAMES}}
        return native,preview
    def test_all_eight_match(self):
        a,b=self.fixture();r=audit(a,b)
        self.assertTrue(r['allEightPassed']);self.assertFalse(r['routingEligible'])
    def test_missing_four_hour(self):
        a,b=self.fixture();del b['frames']['4H'];self.assertFalse(audit(a,b)['allEightPassed'])
    def test_misaligned_close(self):
        a,b=self.fixture();a['frames']['15M']['closeTime']=99;self.assertFalse(audit(a,b)['allEightPassed'])
    def test_material_delta(self):
        a,b=self.fixture();a['frames']['30M']['score']=59;self.assertFalse(audit(a,b)['allEightPassed'])
    def test_wrong_provider_or_symbol(self):
        a,b=self.fixture();b['symbol']='NVDA';self.assertFalse(audit(a,b)['allEightPassed'])
    def test_bad_session(self):
        a,b=self.fixture();a['session']='extended';self.assertFalse(audit(a,b)['allEightPassed'])
if __name__=='__main__':unittest.main()
