import unittest
from datetime import datetime,timedelta
from decimal import Decimal
from unittest.mock import Mock,patch
import routing_profit as rp
import order_worker as ow
from schwab_live_view import model,net_return

stamp=datetime(2026,12,23,10,tzinfo=rp.EASTERN)
ts=int(stamp.timestamp())
daily=[(stamp.date()-timedelta(days=i),100,96,98) for i in range(365,0,-1)
       if (stamp.date()-timedelta(days=i)).weekday()<5]+[(stamp.date(),150,90,101)]

def chart(*args):
    return {'timestamp':[datetime.combine(x[0],stamp.timetz()).timestamp() for x in daily],
            'indicators':{'quote':[dict(high=[x[1] for x in daily],low=[x[2] for x in daily],close=[x[3] for x in daily])]}}

class High(unittest.TestCase):
    def test_threshold(self):
        for price in (99,99.5,100,102):
            plan=rp.profit_exit_plan(price,ts,98,daily,daily_only=True,near_high=True)
            self.assertEqual(plan['priorYearHigh'],100)
            self.assertEqual(plan['profitStrategy'],'yearHigh')
            self.assertGreaterEqual(net_return(price,plan['profitExitPrice']),1)
            self.assertLess(net_return(price,plan['profitExitPrice']-.01),1)
        self.assertEqual(rp.profit_exit_plan(98.99,ts,98,daily,daily_only=True,near_high=True)['profitStrategy'],'daily')
    def test_live(self):
        for rule in ['three-frame-v1','six-frame-v1','six-frame-v2','v3-composite-1','v4-precision-1']:
            price=ow.target(chart,dict(symbol='XYZ',entryRules=rule,invalidation=98.9),Decimal('99'),ts)
            self.assertEqual(price,99.99 if rule=='v4-precision-1' else 100.10)
    def test_replay(self):
        for v in (1,2,3,4):
            r=dict(symbol='XYZ',cohort=f'v{v}-paper',entryAt=ts,publishedAt=ts-1,profitStrategy='daily',nearHighExit=True,invalidation=98.9)
            result=model(r,[(ts,(99,100,99))],daily)
            self.assertEqual(result['strategy'],'daily' if v==4 else 'yearHigh')
            self.assertEqual(result['exitAt'] is None,v!=4)
    def test_actual_fill(self):
        broker=Mock()
        broker.read.return_value=dict(orderLegCollection=[dict(instrument=dict(symbol='XYZ'),instruction='BUY',quantity=1)],
            filledQuantity=1,status='FILLED',orderActivityCollection=[dict(activityType='EXECUTION',
            executionLegs=[dict(quantity=1,price=99,time=stamp.isoformat())])])
        intent=dict(id=1,broker_order_id='55',symbol='XYZ',side='BUY',quantity=1,limit_price=100,
                    exit_signal=dict(symbol='XYZ',entryRules='three-frame-v1',buyOrderType='MARKET',reservedProfitExitPrice='101.11',invalidation=98.9))
        with patch.object(ow,'sql',return_value='1'),patch.object(ow,'account_state',return_value={}),patch.object(ow,'position',return_value=1):
            broker.submit.return_value='100'
            ow.reconcile(intent,broker,chart,True)
            broker.submit.assert_called_once_with('XYZ','SELL',1,Decimal('100.10'))
