import unittest
from datetime import datetime,timezone
from unittest.mock import Mock,patch
from pathlib import Path
import connection_manager as cm
import broker_settings as bs
import order_worker as ow

OWNER='a'*64; KEY='b'*64
# A Monday morning, to test expiration thresholds independent of Sunday checks.
NOW=int(datetime(2026,12,28,14,tzinfo=timezone.utc).timestamp())
class ConnectionTests(unittest.TestCase):
    def test_thresholds_and_legacy(self):
        for hours,kind in [(49,None),(48,'48h'),(25,'48h'),(24,'24h'),(3,'24h'),(2,'2h'),(0,'due'),(-1,'due')]:
            row={'authorizedAt':NOW-cm.WEEK+hours*3600}
            latest=cm.events(row,NOW)
            self.assertEqual(latest[0][0] if latest else None,kind)
        self.assertEqual(cm.events({},NOW),[])
    def test_reconnect_and_restore(self):
        e=cm.events({'authorizedAt':NOW-100,'reconnectRequired':True,'reconnectAt':NOW},NOW)
        self.assertEqual([x[0] for x in e],['expired'])
        e=cm.events({'authorizedAt':NOW-30,'reauthorizedAt':NOW-30},NOW)
        self.assertEqual([x[0] for x in e],['restored'])
    def test_sunday_check(self):
        sunday=int(datetime(2026,12,27,23,30,tzinfo=timezone.utc).timestamp())
        self.assertEqual(cm.events({},sunday)[0][0],'sunday')
        self.assertEqual(cm.events({'authorizedAt':sunday-86400},sunday),[])
    def test_persist_new_date_no_settings_mutation(self):
        with patch.object(bs,'digest',return_value=OWNER),patch.object(bs,'seal',return_value='aa'),patch.object(bs,'sql') as sql:
            self.assertEqual(bs.persist({'refresh_token':'fake','access_token':'fake','expires_in':1800},{'hashValue':'fake'}),OWNER)
            query=sql.call_args.args[0]
            self.assertIn('authorized_at=excluded.authorized_at',query)
            self.assertIn('reconnect_required=false',query)
            self.assertNotIn('trading_settings',query)
            self.assertNotIn('routing_intent',query)
    def test_monitor_read_only_and_status_scope(self):
        with patch.object(cm,'sql',side_effect=['[{"owner_id":"'+OWNER+'","verify":true}]','']),patch.object(ow,'broker_for',return_value=Mock()) as broker,patch.object(ow,'account_state') as read:
            cm.monitor()
            broker.assert_called_once();read.assert_called_once()
        with patch.object(cm,'sql',return_value='{"reconnectRequired":false}') as sql:
            cm.status(OWNER,KEY)
            self.assertIn(OWNER,sql.call_args.args[0]);self.assertIn(KEY,sql.call_args.args[0])
        with self.assertRaises(ValueError):cm.status('invalid',KEY)
    def test_markup_unknown(self):
        self.assertIn('Not recorded',cm.settings_markup({'reconnectRequired':False}))
        self.assertIn('Reauthorization required',cm.settings_markup({'reconnectRequired':True}))
    def test_refresh_metadata_separate(self):
        source=Path(ow.__file__).read_text().split('def _broker_for')[1].split('def account_state')[0]
        self.assertNotIn('authorized_at=',source)
        self.assertIn('last_token_refresh_at=now()',source)
        self.assertIn('except (OSError,ValueError,subprocess.SubprocessError):pass',source)
if __name__=='__main__':unittest.main()
