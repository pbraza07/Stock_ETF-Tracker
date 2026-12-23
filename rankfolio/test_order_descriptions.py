import unittest,json
from unittest.mock import patch
import schwab_live_view as live

def order(oid,side,symbol='WELL'):
    return dict(orderId=oid,orderLegCollection=[dict(instruction=side,quantity=1,instrument=dict(symbol=symbol))])

class Attribution(unittest.TestCase):
    def test_versions(self):
        for rule,v in live.STRATEGIES.items():
            data=[dict(oid=i,side=side,symbol='WELL',origin=rule) for i,side in [(1,'BUY'),(2,'SELL')]]
            with patch.object(live,'sql',return_value=json.dumps(data)):
                ids=live.order_sources('a'*64)
            results=[info['description'] for _,info in live.described_orders(
                [order(1,'BUY'),order(2,'SELL'),order(3,'BUY'),order(1+10,'SELL','VZ')],ids)]
            self.assertEqual(results,[v+' · Open · BUY 1 WELL',v+' · Close · SELL 1 WELL','BUY 1 WELL','SELL 1 VZ'])
    def test_children(self):
        parent=order(1,'BUY')
        child=order(3,'SELL')
        parent['childOrderStrategies']=[dict(orderId=2,childOrderStrategies=[child,order(4,'SELL')])]
        with patch.object(live,'sql',return_value=json.dumps([dict(oid=1,side='BUY',symbol='WELL',origin='adaptive-bracket-1',closing='5')])):
            ids=live.order_sources('a'*64)
        labels=[x['description'] for _,x in live.described_orders([child,parent,order(5,'SELL')],ids)]
        self.assertEqual(labels.count('V4.1 · Close · SELL 1 WELL'),3)
        self.assertEqual(len(labels),4)
    def test_unrelated(self):
        ids={'1':('V1','BUY','WELL'),'2':('V2','BUY','WELL')}
        rows=[x['strategy'] for _,x in live.described_orders([order(1,'BUY','VZ'),order(2,'BUY'),order(3,'SELL')],ids)]
        self.assertEqual(rows,[None,'V2',None])
