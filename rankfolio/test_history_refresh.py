import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone
import sys
from types import SimpleNamespace
import pandas as pd
import history_refresh as h

class HistoryTests(unittest.TestCase):
    def test_holiday_and_early_close(self):
        now=datetime(2026,12,28,14,39,tzinfo=timezone.utc);c=h.calendar(now)
        self.assertEqual(h.expected(c['equities'],now.timestamp()),'2026-12-24')
        self.assertEqual(h.expected(c['futures'],now.timestamp()),'2026-12-24')
        early=datetime(2026,12,24,18,1,tzinfo=timezone.utc).timestamp()
        self.assertEqual(h.expected(c['equities'],early),'2026-12-24')
        self.assertFalse(any(r[0]=='2026-12-25' for r in c['equities']))
        self.assertEqual(h.expected(c['futures'],datetime(2026,12,28,21,30,tzinfo=timezone.utc).timestamp()),'2026-12-24')
    def test_failed_refresh_preserves_data_and_successful_overlay(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);over=root/'history-source';meta=over/'manifest.json';(root/'data').mkdir()
            (root/'data/default_universe.csv').write_text('Symbol\nABC\n')
            (root/h.FILES[0]).write_text('Symbol,Data As Of\nABC,2026-12-24\n')
            (root/h.FILES[1]).write_text('{"updated_at_et":"2026-12-24T18:00:00-05:00"}')
            for f in h.FILES[2:4]:(root/f).write_text('symbol,return\nABC,5\n')
            (root/h.FILES[-1]).write_text('Symbol,Recession Score,Max Profit Score,AsOf\nABC,75,80,2026-12-24T18:00:00-05:00\n')
            for f in h.LEDGERS:(root/f).write_text('{}')
            original=(root/h.FILES[0]).read_bytes();cal={'equities':[['2026-12-24',1,2]],'futures':[['2026-12-24',1,2]]}
            with patch.multiple(h,ROOT=root,OVER=over,META=meta),patch.object(h,'calendar',return_value=cal):
                with patch.object(h,'run',side_effect=ValueError('provider failure')):h.prepare(12,True,'2026-12-24|2026-12-24')
                self.assertEqual((root/h.FILES[0]).read_bytes(),original)
                self.assertEqual(json.loads(meta.read_text())['report']['state'],'partial')
                ranked=pd.DataFrame({'Symbol':['ABC'],'Score':[75.]})
                with patch.dict(sys.modules,current_stock_ranks=SimpleNamespace(rank_snapshot=lambda *a:(ranked,None,None))),patch.object(h,'run'):
                    h.prepare(13,True,'2026-12-24|2026-12-24')
                self.assertEqual(json.loads(meta.read_text())['report']['state'],'completed')
                self.assertTrue(all((over/f).is_file() for f in h.FILES))
                (root/'data/default_universe.csv').write_text('Symbol\nXYZ\n')
                self.assertFalse(h.source_overlay())

if __name__=='__main__':unittest.main()
