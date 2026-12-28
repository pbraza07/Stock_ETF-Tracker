import unittest
from tos_live_release_gate import assess,REFERENCE_ASOF,REQUIRED_CHECKS

GAPS={"5M":.49,"15M":-.12,"30M":2.62,"1H":4.57,"4H":.97,"1D":0,"1W":0,"1Mo":-.02}
class GateTests(unittest.TestCase):
    def test_requested_waiver_does_not_grant_release(self):
        r=assess("ISRG",REFERENCE_ASOF,GAPS,{})
        self.assertTrue(r["replayNumericalAcceptance"])
        self.assertEqual([f for f,x in r["frames"].items() if x["waived"]],["30M","1H"])
        self.assertFalse(r["eligibleForReleaseReview"])
        self.assertFalse(r["routingEligible"])
    def test_no_blanket_waiver(self):
        for symbol,stamp in [("NVDA",REFERENCE_ASOF),("ISRG",REFERENCE_ASOF+60)]:
            self.assertFalse(assess(symbol,stamp,GAPS,{})["replayNumericalAcceptance"])
        self.assertFalse(assess("ISRG",REFERENCE_ASOF,{**GAPS,"1H":4.58},{})["replayNumericalAcceptance"])
        self.assertFalse(assess("ISRG",REFERENCE_ASOF,{**GAPS,"30M":None},{})["replayNumericalAcceptance"])
    def test_all_checks_still_required(self):
        checks=dict.fromkeys(REQUIRED_CHECKS,True)
        r=assess("ISRG",REFERENCE_ASOF,GAPS,checks)
        self.assertTrue(r["eligibleForReleaseReview"])
        self.assertFalse(r["routingEligible"])
        checks["scan_cadence_and_rate_budget"]=False
        self.assertFalse(assess("ISRG",REFERENCE_ASOF,GAPS,checks)["eligibleForReleaseReview"])
if __name__=="__main__":unittest.main()
