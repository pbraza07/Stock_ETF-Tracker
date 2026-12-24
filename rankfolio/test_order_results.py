import unittest,json
from unittest.mock import patch
import schwab_live_view as v
from order_results import completed,executions


def raw(oid,side,prices):
    when='2026-12-23T'+('15:39:32' if side=='BUY' else '16:45:00')+'+00:00'
    return dict(orderId=oid,orderType='LIMIT' if side=='SELL' else 'MARKET',price=101,
        status='FILLED',filledQuantity=len(prices),orderLegCollection=[
        dict(instruction=side,quantity=len(prices),instrument=dict(symbol='ABC'))],
        orderActivityCollection=[dict(activityType='EXECUTION',executionLegs=[
        dict(price=p,quantity=1,time=when) for p in prices])])

def run(orders,tx=None):
    ids=[dict(oid=i,side=s,symbol='ABC',entry_id=1,origin='six-frame-v2') for i,s in [(1,'BUY'),(2,'SELL')]]
    with patch.object(v,'account_details',return_value=({},orders)),patch.object(v,'sql',return_value=json.dumps(ids)):
        return v.broker_activity(lambda *_:tx or [],'abc','token','a'*64)

class Results(unittest.TestCase):
    def test_split(self):
        buy=raw(1,'BUY',[100,99]);sell=raw(2,'SELL',[101,102])
        rows=run([sell,buy,sell,raw(3,'SELL',[101])])['completed']
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['gross'],4)
        self.assertIsNone(rows[0]['net'])
        self.assertIsNone(rows[0]['netPct'])
        self.assertAlmostEqual(rows[0]['grossPct'],400/199)
        self.assertEqual(rows[0]['strategy'],'V2')
        self.assertIn('15:39:32',rows[0]['entryFill'])
        self.assertIn('16:45',rows[0]['targetFill'])
    def test_net(self):
        tx=[dict(type='TRADE',status='VALID',orderId=i,activityId=i,netAmount=amount,
            transferItems=[dict(instrument=dict(assetType='EQUITY',symbol='ABC'),amount=1,price=p)])
            for i,p,amount in [(1,100,-100),(2,101,100.98)]]
        orders=[raw(1,'BUY',[100]),raw(2,'SELL',[101])]
        self.assertEqual(run(orders,tx)['completed'][0]['net'],.98)
        self.assertAlmostEqual(run(orders,tx)['completed'][0]['netPct'],.98)
        tx[0]['netAmount']=-100.10
        row=run(orders,tx)['completed'][0]
        self.assertEqual(row['net'],.88)
        self.assertAlmostEqual(row['netPct'],100*.88/100.10)
        self.assertIsNone(run(orders,tx[:1])['completed'][0]['net'])
    def test_missing_partial(self):
        self.assertFalse(run([raw(1,'BUY',[100,100]),raw(2,'SELL',[101])])['completed'])
        self.assertFalse(run([raw(1,'BUY',[100]),raw(2,'SELL',[0])])['completed'])
        self.assertFalse(run([raw(1,'BUY',[100]),raw(12,'SELL',[101])])['completed'])
    def test_replacement(self):
        old=raw(2,'SELL',[0]);old.update(status='REPLACED',filledQuantity=0,replacedByOrderCollection=[dict(orderId=5)])
        self.assertEqual(run([raw(5,'SELL',[102]),old,raw(1,'BUY',[100])])['completed'][0]['gross'],2)
    def test_stop(self):
        sell=raw(2,'SELL',[95]);sell['orderType']='TRAILING_STOP'
        d=run([sell,raw(1,'BUY',[100])])['completed'][0]
        self.assertIsNone(d['targetFill'])
        self.assertEqual(d['gross'],-5)
        self.assertEqual(d['grossPct'],-5)
        self.assertEqual(run([raw(1,'BUY',[100]),raw(2,'SELL',[100])])['completed'][0]['grossPct'],0)



    def test_manual_exit_is_verified_and_not_target(self):
        buy=raw(1,'BUY',[100]);sell=raw(12,'SELL',[102])
        tx=[dict(type='TRADE',status='VALID',orderId=i,activityId=i,netAmount=amount,
             transferItems=[dict(instrument=dict(assetType='EQUITY',symbol='ABC'),amount=1,price=p)])
             for i,p,amount in [(1,100,-100),(12,102,101.98)]]
        result=run([buy,sell],tx)
        self.assertEqual(result['completed'][0]['net'],1.98)
        self.assertTrue(result['completed'][0]['reconciledManual'])
        self.assertIsNone(result['completed'][0]['targetFill'])
        self.assertFalse(result['pending'])
        self.assertFalse(run([buy,sell,raw(77,'BUY',[100])],tx)['completed'])
        self.assertTrue(run([buy,sell],[])['pending'])
