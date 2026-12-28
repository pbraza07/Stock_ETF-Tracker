import importlib.util
import sys
from types import ModuleType
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
class FeedContractTest(TestCase):
    def test_extended_request_is_explicit_regular_stays_regular(self):
        card=ModuleType("schwab_card_quotes");card.STOCK=None;card.provider=lambda _:None
        market=ModuleType("schwab_market_check")
        market.authorized_grant=lambda _:("owner","opaque")
        market.AuthorizationUnavailable=RuntimeError
        with patch.dict(sys.modules,{"schwab_card_quotes":card,"schwab_market_check":market}):
            spec=importlib.util.spec_from_file_location("isolated_feed",Path(__file__).with_name("schwab_scanner_feed.py"))
            feed=importlib.util.module_from_spec(spec);spec.loader.exec_module(feed)
            calls=[]
            with patch.object(feed,"archived_daily",return_value=[]),patch.object(feed,"get_history",side_effect=lambda g,p:calls.append(p) or {"candles":[]}):
                a=feed.bundle("owner","ISRG","extended-full",1798488480)
                b=feed.bundle("owner","ISRG","full",1798488480)
            self.assertEqual(len(calls),2)
            self.assertEqual(calls[0]["needExtendedHoursData"],"true")
            self.assertEqual(calls[1]["needExtendedHoursData"],"false")
            self.assertEqual(a["sourceMode"],"extended-5m")
            self.assertEqual(b["sourceMode"],"regular-5m")
