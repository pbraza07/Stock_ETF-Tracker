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
