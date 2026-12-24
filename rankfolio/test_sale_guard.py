import unittest
from unittest.mock import patch,Mock
from datetime import datetime,timedelta
import sale_guard as g
import routing_submission as r
import adaptive_paper as p

owner='a'*64
now=datetime(2026,12,23,13,0,tzinfo=g.EASTERN)
def sell(when,shares=1):
    return dict(status='CANCELED',filledQuantity=shares,
        orderLegCollection=[dict(instruction='SELL',instrument=dict(assetType='EQUITY',symbol='BRK/B'))],
        orderActivityCollection=[dict(activityType='EXECUTION',executionLegs=[
            dict(quantity=shares,price=19 if shares else 0,time=when)])])

class SaleDay(unittest.TestCase):
    def test_day(self):
        for stamp,expected in [('2026-12-23T14:35:00Z',True),('2026-12-23T01:00:00Z',False),
                               ('2026-12-24T01:00:00Z',True),('2026-12-24T15:00:00Z',False)]:
            self.assertEqual('BRK.B' in g.fills_today(sell(stamp),now.date()),expected)
    def test_nested_partial(self):
        order=dict(childOrderStrategies=[dict(childOrderStrategies=[sell(now.isoformat())])])
        self.assertEqual(g.fills_today(order,now.date()),{'BRK.B'})
        self.assertFalse(g.fills_today(order,now.date()+timedelta(days=1)))
        self.assertFalse(g.fills_today(sell(now.isoformat(),0),now.date()))
    def test_manual(self):
        broker=Mock(url='https://example.org/accounts/id/orders',headers={})
        tx=dict(time=now.isoformat(),transferItems=[dict(amount=-1,instrument=dict(assetType='EQUITY',symbol='SHOP'))])
        with patch('order_worker.read',side_effect=[[tx],[],[tx],[]]),patch.object(g,'sql',return_value='') as db,patch.object(g.time,'time',return_value=now.timestamp()):
            self.assertFalse(g.allow_entry(owner,'SHOP',broker))
            self.assertTrue(g.allow_entry(owner,'META',broker))
            self.assertIn('INSERT INTO rankfolio.sale_days',db.call_args.args[0])
    def test_durable_and_failure(self):
        with patch.object(g,'sql',return_value='1'),patch.object(g,'broker_sales') as remote:
            self.assertFalse(g.allow_entry(owner,'META',Mock()))
            remote.assert_not_called()
        with patch.object(g,'sql',return_value=''),patch.object(g,'broker_sales',side_effect=TimeoutError):
            self.assertFalse(g.allow_entry(owner,'META',Mock()))
    def test_all_shared_paths(self):
        broker=Mock()
        for cohort in ['live','v1-live','v3-live','v4-live']:
            with patch.object(r,'allow_entry',return_value=False),patch.object(r,'sql') as db:
                self.assertIsNone(r.submit_selected_entry(owner,'any',cohort,'SHOP','Tech',1,10,broker,11,ath_verified=True))
                db.assert_not_called()
            with patch.object(r,'allow_entry',return_value=True),patch.object(r,'sql',return_value='') as db:
                r.submit_selected_entry(owner,'any',cohort,'SHOP','Tech',1,10,broker,11,ath_verified=True)
                self.assertIn('rankfolio.sale_days',db.call_args.args[0])
                self.assertIn('America/New_York',db.call_args.args[0])
        broker.submit.assert_not_called()
    def test_overnight_paper(self):
        ts=int(now.timestamp())
        state=dict(positions=dict(ABC=dict(entry=100,day='2026-12-22',risk=1,stop=99,target=105,qty=1)))
        q=dict(realtime=True,quote=dict(bidPrice=100,askPrice=100.01,lastPrice=100,quoteTime=ts*1000))
        p.advance(state,dict(paper=False),dict(start=ts-3600,end=ts+7200),{},{},dict(ABC=q),ts)
        self.assertIn('ABC',state['entered'])
        self.assertEqual(state['positions'],{})

