import unittest
from datetime import date
from copy import deepcopy
from collections import Counter
from progressive_schwab import evidence, select, snapshot
from schwab_extended_scanner import assess_payload
import test_schwab_extended_scanner as fixtures

class ProgressiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.ExtendedScannerTests.setUpClass()
        cls.c=fixtures.ExtendedScannerTests.cutoff
        cls.s=fixtures.ExtendedScannerTests.sessions
        cls.minute=fixtures.ExtendedScannerTests.minute
        cls.daily=fixtures.ExtendedScannerTests.daily
        cls.a=assess_payload('AAPL',cls.minute,cls.daily,cls.c,cls.s)
        cls.history,cls.alternate=evidence()
    def run_select(self,a=None,now=None,h=None):
        return select('AAPL',self.a if a is None else a,self.c if now is None else now,self.s,self.history if h is None else h)
    def test_evidence_all_162(self):
        self.assertEqual(len(self.history),162)
        frames=Counter(f for r in self.history.values() for f,v in r.items() if v)
        self.assertEqual(dict(frames),{'5M':156,'15M':156,'30M':156,'1H':159,'4H':149,'1D':158,'1W':117,'1Mo':83})
        self.assertEqual(self.alternate,{'BMO','PH','RY','TD'})
    def test_shadow_and_clock(self):
        result=self.run_select()
        self.assertEqual(result['schwabCount'],8)
        self.assertFalse(result['routingEligible'])
        self.assertFalse(result['publishedGradesChanged'])
        self.assertEqual(result['frames']['1H']['time'],self.a['strategyFrames']['1H']['time'])
        self.assertFalse(result['frames']['4H']['chartClockCompatibleWithStrategy'])
    def test_frame_fallback_without_affecting_other_frames(self):
        a=deepcopy(self.a);a['frames']['30M']['coverageVerified']=False
        r=self.run_select(a)
        self.assertEqual(r['schwabCount'],7)
        self.assertEqual(r['frames']['30M']['source'],'existing-published')
        self.assertIsNone(r['frames']['30M']['score'])
        self.assertTrue(r['frames']['30M']['keepPublishedGrade'])
    def test_reject_wrong_symbol_provider_model_or_stale(self):
        for key,val in [('symbol','MSFT'),('provider','Yahoo'),('model','other'),('asOf',self.c-121),('asOf',self.c+1),('routingEligible',True)]:
            a=deepcopy(self.a);a[key]=val
            self.assertEqual(self.run_select(a)['fallbackCount'],8,key)
    def test_reject_missing_history_nan_invalid_and_boundary(self):
        self.assertEqual(self.run_select(h={})['fallbackCount'],8)
        for k,v in [('score',float('nan')),('score',101),('score',True),('bars',199),('fresh',False),('expectedClose',self.c),('time',self.c)]:
            a=deepcopy(self.a);a['frames']['15M'][k]=v
            self.assertTrue(self.run_select(a)['frames']['15M']['keepPublishedGrade'],k)
        self.assertTrue(self.run_select(now=self.c+120)['frames']['5M']['keepPublishedGrade'])
    def test_snapshot_no_calls_for_unknown_and_two_for_known(self):
        calls=[]
        def get(path,p):
            calls.append((path,p));return self.daily if p['frequencyType']=='daily' else self.minute
        self.assertEqual(snapshot(get,'NOTREAL',self.c,clock=lambda:self.c)['fallbackCount'],8)
        self.assertEqual(calls,[])
        result=snapshot(get,'AAPL',self.c,clock=lambda:self.c)
        self.assertEqual(result['schwabCount'],8);self.assertEqual(len(calls),2)
        self.assertTrue(all(p=='/marketdata/v1/pricehistory' for p,_ in calls))
    def test_all_universe_selection_preserves_entire_legacy_fallback(self):
        for symbol,eligible in self.history.items():
            a=dict(self.a,symbol=symbol)
            r=select(symbol,a,self.c,self.s,self.history)
            self.assertEqual(r['schwabCount'],sum(eligible.values()),symbol)
            self.assertFalse(r['routingEligible'])
            for f,v in eligible.items():
                self.assertEqual(r['frames'][f]['keepPublishedGrade'],not v)
                self.assertFalse(r['frames'][f]['routingEligible'])
