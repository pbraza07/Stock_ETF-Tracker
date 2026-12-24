import unittest
from unittest.mock import patch
from datetime import datetime,timedelta
import schwab_live_view as v

class Statement(unittest.TestCase):
    def test_invalid(self):
        with patch.object(v,'sql',return_value='2020-01'):
            with self.assertRaises(ValueError):
                v.statement('a'*64,'/statement?month=2020-15')
    def test_eastern_boundary(self):
        first=(datetime.now(v.EASTERN).replace(day=1)-timedelta(days=1)).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
        month=first.strftime('%Y-%m')
        end=(first+timedelta(days=32)).replace(day=1)
        samples=[dict(exitFill=t.astimezone(v.timezone.utc).isoformat()) for t in [first-timedelta(seconds=1),first,end-timedelta(seconds=1),end]]
        with patch.object(v,'sql',return_value=month),patch.object(v,'authorized_grant',return_value=('hash','token')),patch.object(v,'provider',return_value=lambda *a:[]),patch.object(v,'order_sources',return_value={}),patch.object(v,'completed',return_value=samples):
            r=v.statement('a'*64,'/statement?month='+month)
            self.assertEqual(r['completed'],samples[1:3])
            self.assertFalse(r['limited'])


    def test_missing_sell_detail(self):
        from test_order_results import raw
        now=datetime.now(v.EASTERN)
        month=now.strftime('%Y-%m')
        buy=raw(1,'BUY',[100]);sell=raw(2,'SELL',[102])
        for o in [buy,sell]:
            o['orderActivityCollection'][0]['executionLegs'][0]['time']=(now-timedelta(minutes=3 if o is buy else 1)).isoformat()
        ids={'1':('V2','BUY','ABC','1',(now-timedelta(minutes=3)).isoformat()),'2':('V2','SELL','ABC','1',(now-timedelta(minutes=1)).isoformat())}
        def get(path,fields):
            if path.endswith('/orders'):return [buy]
            if path.endswith('/orders/2'):return sell
            if path.endswith('/transactions'):return []
            raise AssertionError(path)
        with patch.object(v,'sql',return_value=month),patch.object(v,'authorized_grant',return_value=('hash','token')),patch.object(v,'provider',return_value=get),patch.object(v,'order_sources',return_value=ids):
            result=v.statement('a'*64,'/statement?month='+month)
        self.assertEqual(result['completed'][0]['gross'],2)
        self.assertFalse(result['limited'])
