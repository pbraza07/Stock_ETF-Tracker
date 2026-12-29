import unittest
from decimal import Decimal
from unittest.mock import patch,Mock
import broker_settings as settings
import v4_schwab as v
import routing_submission as route
import v3_scorecard as card

class TestV4(unittest.TestCase):
    def test_consent(self):
        fields=dict(mode=['shares'],shares=['1'],dollars=['100'],v4_live=['on'],live=['on'])
        with patch.object(settings,'settings',return_value={}),patch.object(settings,'sql') as sql:
            with self.assertRaises(ValueError):settings.save('a'*64,fields)
            sql.assert_not_called()
            settings.save('a'*64,dict(fields,v4_ack=['on']))
            self.assertIn('v4_live_enabled_at',sql.call_args.args[0])
    def test_quote(self):
        signal=dict(barAt=9900,cutoff=11000,invalidation=95,ceiling=102,atr=2)
        q=dict(quoteTime=10000000,bidPrice=99.95,askPrice=100,lastPrice=100)
        def check(**overrides):
            return v.current_ask(lambda *_:{'GE':dict(realtime=True,quote=dict(q,**overrides))},'GE',signal)
        with patch.object(v.time,'time',return_value=10000):
            self.assertEqual(check(),100)
            self.assertIsNone(check(quoteTime=9969000))
            self.assertIsNone(check(bidPrice=98))
            self.assertIsNone(check(askPrice=101,bidPrice=100.95))
            signal['atr']=5
            self.assertIsNone(check())
    def test_candidate(self):
        row=dict(symbol='GE',status='Pending',p=.7,x=[75,80,2,2,1,0,0,1],t=9000,detected=9500,level=90)
        self.assertTrue(v.qualifies(row,9600))
        for fields in [dict(status='Filtered'),dict(p=.64),dict(t=8000),dict(detected=9300),dict(symbol='BAD')]:
            self.assertFalse(v.qualifies(dict(row,**fields),9600))
    def test_no_reservation_no_order(self):
        broker=Mock()
        with patch.object(route,'allow_entry',return_value=True),patch.object(route,'sql',return_value='') as db:
            route.submit_selected_entry('a'*64,'test','v4-live','GE','Industrials',1,100,broker,102,ath_verified=True,portfolio_cash=Decimal('1000'))
            broker.submit.assert_not_called()
            query=db.call_args.args[0]
            for gate in ['v4_live_enabled_at IS NOT NULL','enabled_at IS NOT NULL','ownerId','v4-precision-1','ON CONFLICT DO NOTHING']:
                self.assertIn(gate,query)
    def test_missing_verified_cash_does_not_reserve_or_route(self):
        broker=Mock()
        with patch.object(route,'allow_entry',return_value=True),patch.object(route,'sql') as db:
            self.assertIsNone(route.submit_selected_entry('a'*64,'test','v4-live','GE','Industrials',1,100,broker,102,ath_verified=True))
            db.assert_not_called()
            broker.submit.assert_not_called()
    def test_private_paper(self):
        record=dict(payload=dict(symbol='GE',barAt=9000,publishedAt=9030,score=76),outcome=dict(entry=100,entryAt=9300,netReturn=.5))
        with patch.object(card,'rows',side_effect=[[],[record],[],[],[]]),patch.object(card,'sql',return_value='on'):
            d=card.snapshot('a'*64)
            self.assertFalse(d['rows'])
            self.assertEqual(d['v4']['rows'][0]['cohort'],'v4-paper')

