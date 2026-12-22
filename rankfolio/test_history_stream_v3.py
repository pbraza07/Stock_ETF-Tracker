"""Provider fixtures and temporal replay tests. No network, brokerage, or database actions."""
import sys, types, re, math, unittest
from datetime import datetime,timedelta,time as clock
from unittest.mock import patch
class TestResearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mock=types.SimpleNamespace(**{k:None for k in ('ORIGIN','TOKEN','quote_owner','quote_session','reply','RENEW_BEFORE_SECONDS','provider')},STOCK=re.compile(r'[A-Z][A-Z0-9.-]{0,14}'),ERRORS=(ValueError,OSError,KeyError,TypeError,AttributeError),number=lambda n:type(n) in (int,float) and math.isfinite(n))
        with patch.dict(sys.modules,{'schwab_card_quotes':mock,'schwab_market_check':types.SimpleNamespace(AuthorizationUnavailable=ValueError,authorized_grant=None)}):
            import schwab_history_research as hist
            import schwab_stream_live as stream
            import v3_backtest as replay
        cls.hist=hist;cls.stream=stream;cls.replay=replay
    def test_stream_requires_entitlement_and_trade_timestamp(self):
        now=1700000000000
        row={'delayed':False,'3':100,'35':now-1000,'34':now,'1':99,'2':101}
        result=self.stream.normalize('LEVELONE_EQUITIES',row,None,now)
        self.assertEqual(result['at'],now-1000);self.assertEqual(result['quoteAt'],now)
        later=self.stream.normalize('LEVELONE_EQUITIES',{'delayed':False,'34':now+1000,'1':100,'2':101},result,now+1000)
        self.assertEqual(later['at'],now-1000)
        self.assertIsNone(self.stream.normalize('LEVELONE_EQUITIES',dict(row,delayed=True),None,now))
        self.assertIsNone(self.stream.normalize('LEVELONE_EQUITIES',{'delayed':False,'3':100,'35':now+99999},None,now))
        self.assertEqual(self.stream.normalize('LEVELONE_FUTURES',{'delayed':False,'3':7000,'11':now},None,now)['price'],7000)
    def test_complete_bars_only(self):
        et=self.hist.ET
        start=int(datetime(2026,12,21,9,30,tzinfo=et).timestamp())
        raw={'candles':[dict(datetime=(start+i*300)*1000,open=100,high=101,low=99,close=100,volume=5) for i in range(4)]}
        rows=self.hist.normalize(raw,'5m',start+900)
        self.assertEqual(len(rows),3)
        self.assertEqual(self.hist.aggregate(rows,'15M',start+900)[0],[start+900,100,101,99,100,15])
        self.assertEqual(self.hist.aggregate(rows[1:],'15M',start+900),[])
    def test_replay_no_lookahead_and_no_fabricated_spread(self):
        et=self.hist.ET
        day=datetime(2026,12,21,9,30,tzinfo=et)
        start=int(day.timestamp());intraday=[]
        for i in range(78):
            intraday.append([start+i*300,100,103,99,100,1000])
        daily=[]
        for i in range(250):
            t=int((day-timedelta(days=251-i)).replace(hour=0,minute=0).timestamp())
            daily.append([t,100,110,90,100,1000])
        # Deterministic score fixture isolates replay timing; score engine separately
        # uses a frozen copy of the production V3 technical formula.
        score={'score':100,'components':{'Relative volume':100},'atr':2}
        with patch.object(self.replay,'score_bars',return_value=score),patch.object(self.replay,'overhead_resistance',return_value=110),patch.object(self.replay,'ema',side_effect=lambda xs,n:[v-1.1+i*.001 for i,v in enumerate(xs)]):
            result=self.replay.replay(intraday,daily,{'SPY':daily,'QQQ':daily},{},10,start+78*300)
        self.assertEqual(result['coverage']['observedLiquidity'],0)
        self.assertEqual(result['scenarios']['observed']['entries'],0)
        self.assertGreater(result['scenarios']['upperBound']['entries'],0)
        for trade in result['scenarios']['upperBound']['trades']:
            self.assertGreaterEqual(trade['entryAt'],trade['signalAt'])
            self.assertGreaterEqual(trade['entryAt'],start+900)
    def test_score_bounds(self):
        self.assertIsNone(self.replay.grade(80,None));self.assertEqual(self.replay.grade(70,.25),70);self.assertEqual(self.replay.grade(70,0),80)
if __name__=='__main__':unittest.main()
