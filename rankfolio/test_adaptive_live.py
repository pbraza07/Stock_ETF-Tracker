import unittest
from unittest.mock import patch,Mock
import adaptive_live as a,broker_settings as settings
from schwab_orders import limit_order

class TestLive(unittest.TestCase):
    def setUp(self):
        self.b=Mock()
        self.body=a.bracket('ABC',10,100,.02)
        self.body.update(status='FILLED',filledQuantity=10)
        self.legs=self.body['childOrderStrategies'][0]['childOrderStrategies']
        for n,x in enumerate(self.legs):x.update(status='WORKING',filledQuantity=0,cancelable=True,orderId=n+2)
        self.b.read.return_value=self.body
        self.i=dict(symbol='ABC',id=1,quantity=10,broker_order_id='1',exit_signal=dict(close=2000,expires=1100))
        for key in ('allow_entry','record_sale','sql','submit','cancel','account_state','record'):
            p=patch.object(a,key);setattr(self,key,p.start());self.addCleanup(p.stop)
        self.submit.return_value='99'
        self.sql.return_value='1'
        self.account_state.return_value={'positions':[dict(longQuantity=10,shortQuantity=0,instrument=dict(symbol='ABC'))]}
    def run_at(self,t=1800):
        a.manage(self.i,self.b,t)
    def test_bracket(self):
        self.assertEqual(self.body['orderStrategyType'],'TRIGGER')
        self.assertEqual(self.legs[0]['price'],'103.00')
        self.assertEqual(self.legs[1]['stopPriceOffset'],1.5)
        self.run_at(1200)
        self.cancel.assert_not_called()
        self.submit.assert_not_called()
    def test_cancel_fill_race(self):
        self.run_at()
        self.cancel.assert_called_once()
        self.legs[0].update(status='FILLED',filledQuantity=10)
        self.legs[1].update(status='CANCELED')
        self.run_at()
        self.submit.assert_not_called()
        self.record.assert_called_with(self.i,'Closed',True)
    def test_partial(self):
        self.body.update(status='PARTIALLY_FILLED',filledQuantity=3,cancelable=True)
        self.run_at(1200)
        self.cancel.assert_called_once()
        self.submit.assert_not_called()
        self.body.update(status='CANCELED')
        for x in self.legs:x.update(status='CANCELED')
        self.account_state.return_value['positions'][0]['longQuantity']=3
        self.run_at(1201)
        self.assertEqual(self.submit.call_args.args[1]['orderLegCollection'][0]['quantity'],3)
    def test_close(self):
        for x in self.legs:x.update(status='CANCELED')
        self.run_at()
        self.assertEqual(self.submit.call_args.args[1]['orderType'],'MARKET')
        self.i['exit_signal'].update(closing=True)
        self.run_at()
        self.submit.assert_called_once()
    def test_restart(self):
        self.i['broker_order_id']=None
        self.run_at()
        self.b.read.assert_not_called()
        self.submit.assert_not_called()
    def test_position(self):
        for x in self.legs:x.update(status='CANCELED')
        self.account_state.return_value['positions']=[]
        self.run_at()
        self.submit.assert_not_called()
    def test_default_off(self):
        with patch.object(settings,'sql') as db,patch.object(settings,'settings',return_value={}):
            fields=dict(mode=['shares'],shares=['1'],dollars=['500'],v41_controls=['1'])
            settings.save('a'*64,fields)
            self.assertIn(',False,NULL)',db.call_args.args[0])
            fields['v41_live']=['on']
            with self.assertRaises(ValueError):settings.save('a'*64,fields)
            settings.save('a'*64,dict(fields,v41_ack=['on']))
            self.assertIn(',False,now())',db.call_args.args[0])
    def test_guard(self):
        for x in [dict(enabled_at=1),dict(v41_live_enabled_at=1)]:
            a.enter(x,self.b,None,[])
        self.submit.assert_not_called()
    def test_entry(self):
        now=1797951600
        session=dict(start=now-1800,end=now+21000)
        feed=dict(window=session,asOf=now-6000,missing=[],last='2026-12-21',
            latest=dict(date='2026-12-21',picks=[dict(symbol='ABC',dailyVol=.02,probability=60,expected=.5,weight=1)]))
        cfg=dict(enabled_at=1,v41_live_enabled_at=1,owner_id='a'*64,symbols=['ABC'],sectors=[],sizing_mode='shares',shares=1)
        quote=dict(realtime=True,quote=dict(bidPrice=99.99,askPrice=100,lastPrice=100,netChange=1,quoteTime=now*1000))
        self.account_state.return_value=dict(currentBalances=dict(cashAvailableForTrading=150))
        chart=lambda *args:dict(meta=dict(currentTradingPeriod=dict(regular=session)))
        with patch.object(a.time,'time',return_value=now),patch.object(a,'read',return_value=feed),patch.object(a,'categories',return_value={}),patch.object(a,'provider',return_value=lambda *args:dict(ABC=quote)),patch.object(a,'adaptive_entry_gate',return_value=True) as gate:
            feed['missing']=['x']
            a.enter(cfg,self.b,chart,[])
            self.submit.assert_not_called()
            feed['missing']=[]
            self.allow_entry.return_value=False
            a.enter(cfg,self.b,chart,[])
            self.submit.assert_not_called()
            self.allow_entry.return_value=True
            gate.return_value=False
            a.enter(cfg,self.b,chart,[])
            self.submit.assert_not_called()
            gate.return_value=True
            a.enter(cfg,self.b,chart,[])
            self.submit.assert_called_once()
            self.sql.return_value=''
            a.enter(cfg,self.b,chart,[])
            self.submit.assert_called_once()

