import unittest
from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo
from scanner_progressive_cycle import run, candidate, BRIDGE_TIMEOUT_SECONDS
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError
from schwab_technical_grades import ALL_FRAMES, expected_series, sessions_for_day, day_of

class CycleTests(unittest.TestCase):
    def setUp(self):
        self.now=int(datetime(2026,12,29,9,52,tzinfo=ZoneInfo('America/New_York')).timestamp())
        self.status={'finished':self.now-2,'lastSuccess':self.now-2,'scanSlot':self.now//900}
        expected=expected_series(sessions_for_day(day_of(self.now)),self.now)
        self.scores={s:{f:{'score':70,'time':expected[f][-1]} for f in ALL_FRAMES} for s in ('AAPL','ISRG','MSFT')}
    def test_fallback_all_symbols_unchanged(self):
        old=deepcopy(self.scores);calls=[]
        def fetch(symbol):calls.append(symbol);raise OSError('unavailable')
        r=run(self.status,self.scores,self.now,fetch=fetch,clock=lambda:self.now)
        self.assertEqual(len(calls),1);self.assertEqual(r['bridgeStatus'],'bridge-unavailable');self.assertEqual(old,self.scores)
        self.assertTrue(all(x['publishedFallbackCurrent']==3 for x in r['frameCounts'].values()));self.assertFalse(r['routingEligible'])
    def test_no_auth_on_old_or_failed_scan(self):
        for status in ({},dict(self.status,rateLimited=True),dict(self.status,scanSlot=0),dict(self.status,lastSuccess=0)):
            r=run(status,self.scores,self.now,fetch=lambda s:self.fail('read on skipped scan'),clock=lambda:self.now)
            self.assertIsNone(r['sample'])
    def test_unverified_fallback_label(self):
        self.scores['AAPL']['5M']['time']-=600
        r=run(self.status,self.scores,self.now,fetch=lambda s:{},clock=lambda:self.now)
        self.assertEqual(r['frameCounts']['5M']['publishedFallbackUnverified'],1)
    def test_only_aligned_candidate_in_diagnostic(self):
        def fetch(s):
            row=dict(source='Schwab',score=80,time=self.now-120,expectedClose=self.now-120,strategyExpectedClose=self.now-120,keepPublishedGrade=False,chartClockCompatibleWithStrategy=True,routingEligible=False)
            return dict(symbol=s,asOf=self.now,mode='progressive-shadow',routingEligible=False,publishedGradesChanged=False,frames={'5M':row})
        r=run(self.status,self.scores,self.now,fetch=fetch,clock=lambda:self.now)
        self.assertEqual(r['frameCounts']['5M']['schwabCandidate'],1);self.assertEqual(r['frameCounts']['15M']['publishedFallbackCurrent'],3)
        self.assertFalse(r['publishedGradesChanged'])

    def test_timeout_budget_and_status(self):
        with patch('scanner_progressive_cycle.identity',return_value='test-oidc'), patch('scanner_progressive_cycle.urlopen') as opener:
            response=MagicMock()
            response.read.return_value=b'{}'
            opener.return_value.__enter__.return_value=response
            self.assertEqual(candidate('AAPL'),{})
            self.assertEqual(opener.call_args.kwargs['timeout'],BRIDGE_TIMEOUT_SECONDS)
            self.assertGreater(BRIDGE_TIMEOUT_SECONDS,8)
            self.assertLess(BRIDGE_TIMEOUT_SECONDS,50)
        for code,label in ((401,'bridge-unauthenticated'),(403,'bridge-forbidden'),(429,'bridge-rate-limited'),(503,'bridge-service-unavailable')):
            def fetch(symbol):raise HTTPError('https://example.invalid',code,'mock',None,None)
            r=run(self.status,self.scores,self.now,fetch=fetch,clock=lambda:self.now)
            self.assertEqual(r['bridgeStatus'],label)
            self.assertEqual(r['bridgeHttpStatus'],code)
            self.assertIsNotNone(r['bridgeLatencyMs'])
            self.assertFalse(r['routingEligible'])
        def timed_out(s):raise TimeoutError()
        r=run(self.status,self.scores,self.now,fetch=timed_out,clock=lambda:self.now)
        self.assertEqual(r['bridgeStatus'],'bridge-timeout')
        self.assertIsNone(r['bridgeHttpStatus'])

    def test_research_evidence_reports_without_score_or_routing(self):
        def fetch(symbol):
            return dict(symbol=symbol,asOf=self.now,mode='progressive-shadow',routingEligible=False,
              publishedGradesChanged=False,frames={'4H':dict(source='existing-published',score=None,
              keepPublishedGrade=True,routingEligible=False,currentDataVerified=True,reason='historical-coverage-not-verified')})
        r=run(self.status,self.scores,self.now,fetch=fetch,clock=lambda:self.now)
        self.assertEqual(r['sampleFrameEvidence']['4H'],dict(currentDataVerified=True,
            strategyAlignedCandidate=False,reason='historical-coverage-not-verified'))
        self.assertFalse(r['routingEligible'])
