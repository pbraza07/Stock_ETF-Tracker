import unittest
from unittest.mock import patch
from validate_schwab_grade_api import validate, PriceHistoryOnly, ValidationUnavailable
from test_schwab_technical_grades import fixture
from schwab_technical_grades import calculate

class ValidationTests(unittest.TestCase):
    def test_all_eight_ready_passes_gate(self):
        now,sessions,m,d=fixture()
        with patch("validate_schwab_grade_api.snapshot",return_value=calculate(m,d,sessions,now)):
            report=validate(object(),["MO"],now)
        self.assertTrue(report["allEightVerified"])
        self.assertFalse(report["routingEligible"])
    def test_missing_4h_fails_gate(self):
        now,sessions,m,d=fixture()
        with patch("validate_schwab_grade_api.snapshot",return_value=calculate({"candles":m["candles"][-3000:]},d,sessions,now)):
            report=validate(object(),["MO"],now)
        self.assertFalse(report["allEightVerified"])
        self.assertEqual(report["symbols"]["MO"]["frames"]["4H"]["status"],"insufficient_history")
    def test_non_market_history_get_blocked_without_network(self):
        getter=PriceHistoryOnly("not-a-real-token",delay=0)
        with self.assertRaises(ValidationUnavailable):
            getter("/trader/v1/accounts",{})
        self.assertEqual(getter.calls,0)
    def test_no_credentials_fails_closed(self):
        with patch.dict("os.environ",{},clear=True):
            from validate_schwab_grade_api import main
            with patch("sys.argv",["validate_schwab_grade_api.py","MO"]),patch("builtins.print") as out:
                self.assertEqual(main(),2)
                self.assertIn('"allEightVerified": false',out.call_args.args[0])

if __name__=="__main__":unittest.main()
