import unittest
from decimal import Decimal
from unittest.mock import Mock, patch
from pathlib import Path
import broker_settings
import routing_submission as routing
from v2_risk import parse_limits,cash_only,filled_cost,entry_quantity,reservation_clause

OWNER='a'*64
def fields(trade='5000', cap='20000', slots='4'):
    return {'v2_dollars':[trade],'v2_max_exposure':[cap],'v2_max_positions':[slots]}

class RiskTests(unittest.TestCase):
    def test_limits(self):
        self.assertEqual(parse_limits(fields()),(Decimal(5000),Decimal(20000),4))
        for invalid in [fields('5000','4000'),fields('NaN'),fields('0'),fields('1.001'),fields(slots='0'),fields(slots='101')]:
            with self.assertRaises((ValueError,ArithmeticError)):parse_limits(invalid)
    def test_cash(self):
        self.assertEqual(cash_only({'buyingPower':100000}),0)
        self.assertEqual(cash_only({'cashBalance':500,'buyingPower':100000,'cashAvailableForTrading':1000}),500)
        self.assertEqual(cash_only({'cashBalance':500,'settledCash':200}),200)
        self.assertEqual(cash_only({'cashBalance':-100,'buyingPower':10000}),0)
    def test_fills(self):
        order={'orderActivityCollection':[{'activityType':'EXECUTION','executionLegs':[{'quantity':2,'price':120},{'quantity':1,'price':122}]}]}
        self.assertEqual(filled_cost(order,Decimal(3)),362)
        self.assertIsNone(filled_cost(order,Decimal(4)))
    def route(self,cohort, cash, reservation='12', enabled=True):
        broker=Mock();broker.submit.return_value='987'
        with patch.object(routing,'allow_entry',return_value=True),patch.object(routing,'sql',side_effect=[reservation,'12']) as sql:
            result=routing.submit_selected_entry(OWNER,'abc',cohort,'ABC','Technology',50,100,broker,101,ath_verified=True,portfolio_enabled=enabled,portfolio_cash=cash)
            return result,broker,sql
    def test_v2_limit_and_atomic_cap(self):
        result,broker,sql=self.route('live',Decimal(10000))
        self.assertEqual(result,'987')
        broker.submit.assert_called_once_with('ABC','BUY',50,Decimal('100.00'))
        query=sql.call_args_list[0].args[0]
        for token in ['BEGIN; DO','FOR UPDATE; END','v2_max_positions','v2_max_exposure','v2_dollars','portfolio_risk_usage','max(pending)','max(unverified)',"'buyOrderType','LIMIT'",'COMMIT;']:
            self.assertIn(token,query)
        self.assertLess(query.index('FOR UPDATE; END'),query.index('INSERT INTO'))
    def test_no_cash_no_order(self):
        for cash in [None,Decimal(4999),Decimal('NaN')]:
            result,broker,sql=self.route('live',cash)
            self.assertIsNone(result);broker.submit.assert_not_called();sql.assert_not_called()
    def test_no_reservation_no_broker(self):
        result,broker,sql=self.route('live',Decimal(10000),reservation='')
        self.assertIsNone(result);broker.submit.assert_not_called()
    def test_all_strategies_limit_and_standard_mode(self):
        for cohort in ['live','v1-live','v3-live','v4-live']:
            result,broker,sql=self.route(cohort,Decimal(10000))
            broker.submit.assert_called_once_with('ABC','BUY',50,Decimal('100.00'))
            self.assertIn('portfolio_risk_usage',sql.call_args_list[0].args[0])
            self.assertIn('s.portfolio_risk_enabled IS TRUE',sql.call_args_list[0].args[0])
            result,broker,sql=self.route(cohort,None,enabled=False)
            broker.submit.assert_called_once_with('ABC','BUY',50,None)
            self.assertNotIn('portfolio_risk_usage',sql.call_args_list[0].args[0])
            self.assertIn('s.portfolio_risk_enabled IS FALSE',sql.call_args_list[0].args[0])
    def test_adaptive_uses_shared_guard(self):
        source=Path(__file__).with_name('adaptive_live.py').read_text()
        self.assertIn('reservation_clause("cfg",qty,price,portfolio_enabled,cash)',source)
        self.assertIn('{owner_lock(owner)} WITH cfg',source)
        self.assertIn('entry_quantity(c,price,portfolio_enabled)',source)
        self.assertIn('cfg.portfolio_risk_enabled IS TRUE',reservation_clause('cfg',50,Decimal(100),True,Decimal(10000)))
        self.assertIn('cfg.portfolio_risk_enabled IS FALSE',reservation_clause('cfg',1,Decimal(100),False))
        settings={'v2_dollars':5000,'sizing_mode':'shares','shares':1}
        self.assertEqual(entry_quantity(settings,Decimal(100),True),50)
        self.assertEqual(entry_quantity(settings,Decimal(100),False),1)
    def test_settings_save_and_legacy_form(self):
        base={'mode':['dollars'],'shares':['1'],'dollars':['10000'],'version':['V2']}
        with patch.object(broker_settings,'sql') as sql:
            broker_settings.save(OWNER,dict(base,**fields('6000','24000','4'),v2_risk_form=['1']))
            self.assertIn('6000,24000,4,True)',sql.call_args.args[0])
            self.assertIn('v2_dollars=CASE WHEN True',sql.call_args.args[0])
            broker_settings.save(OWNER,base)
            self.assertIn('v2_dollars=CASE WHEN False',sql.call_args.args[0])
            self.assertIn('portfolio_risk_enabled=CASE WHEN False',sql.call_args.args[0])
            broker_settings.save(OWNER,dict(base,portfolio_risk_form=['1']))
            self.assertIn('5000,20000,4,False)',sql.call_args.args[0])
            self.assertIn('portfolio_risk_enabled=CASE WHEN True',sql.call_args.args[0])
    def test_migration_additive(self):
        sql=Path(__file__).with_name('migrations').joinpath('001_execution.sql').read_text().split('-- V2-only entry controls:')[1]
        for token in ['DEFAULT 5000','DEFAULT 20000','DEFAULT 4','terminal_at IS NULL',"side='BUY'","buyOrderType'='LIMIT'","committed IS NULL"]:
            self.assertIn(token,sql)
        self.assertNotIn('DELETE FROM',sql)
if __name__=='__main__':unittest.main()
