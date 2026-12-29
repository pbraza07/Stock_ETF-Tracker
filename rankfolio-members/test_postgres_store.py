"""Requires an isolated disposable test Postgres; never use a production DSN."""
import os
import unittest
from decimal import Decimal
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from postgres_store import PostgresStore
from member_portal import ADMIN
from provision_members import provision_on_connection, repair_connect_on_connection
import time

ADMIN_DSN=os.environ.get('RF_PG_ISOLATED_TEST_ADMIN_DSN')
MEMBER_DSN=os.environ.get('RF_PG_ISOLATED_TEST_MEMBER_DSN')

@unittest.skipUnless(ADMIN_DSN and MEMBER_DSN,'isolated PostgreSQL fixture unavailable')
class PostgresTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Explicit guard: only disposable CI local database.
        for dsn in (ADMIN_DSN,MEMBER_DSN):
            cfg=psycopg.conninfo.conninfo_to_dict(dsn)
            if cfg.get('host') not in ('localhost','127.0.0.1') or cfg.get('dbname')!='rf_members_ci':
                raise RuntimeError('Refuse non-disposable database')
        with psycopg.connect(ADMIN_DSN,autocommit=True) as c:
            c.execute('REVOKE CONNECT ON DATABASE rf_members_ci FROM PUBLIC')
            c.execute('CREATE SCHEMA rankfolio')
            c.execute('CREATE TABLE rankfolio.broker_connection(owner_id text PRIMARY KEY)')
            c.execute('CREATE TABLE rankfolio.routing_intent(owner_id text,signal_id text,symbol text,side text,broker_order_id text,broker_snapshot jsonb,exit_signal jsonb)')
            c.execute('CREATE TABLE rankfolio.schwab_quote_cache(owner_id text,symbol text,quote jsonb,source_ms bigint,observed_at timestamptz,PRIMARY KEY(owner_id,symbol))')
            c.execute("INSERT INTO rankfolio.broker_connection VALUES ('fake-owner')")
            def buy(sym, signal, cost):
                snap='{"status":"FILLED","filled":2' + (',"filledCost":"'+str(cost)+'"' if cost is not None else '')+'}'
                c.execute("INSERT INTO rankfolio.routing_intent VALUES ('fake-owner',%s,%s,'BUY',%s,%s::jsonb,'{\"strategyVersion\":\"V2\"}')",(signal,sym,'fake-'+signal,snap))
            buy('AAA','a',200);buy('BBB','b',None);buy('CCC','c',200);buy('DDD','d',200);buy('EEE','e',200)
            c.execute("INSERT INTO rankfolio.routing_intent VALUES ('fake-owner','d','DDD','SELL','fake-d-sell','{\"status\":\"FILLED\",\"filled\":2}',NULL)")
            c.execute("INSERT INTO rankfolio.routing_intent VALUES ('fake-owner','e','EEE','SELL','fake-e-replaced','{\"status\":\"REPLACED\",\"filled\":1}',NULL)")
            for sym in ('AAA','BBB','CCC','DDD','EEE'):
                c.execute("INSERT INTO rankfolio.schwab_quote_cache VALUES ('fake-owner',%s,'{\"price\":110,\"realtime\":true}',(extract(epoch from now())*1000)::bigint,now())",(sym,))
            c.execute("UPDATE rankfolio.schwab_quote_cache SET source_ms=source_ms-3600000, observed_at=observed_at-interval '1 hour' WHERE symbol='CCC'")
            # Force a share precondition failure and verify the ENTIRE migration rolls back.
            c.execute("INSERT INTO rankfolio.broker_connection VALUES ('second-fake-owner')")
            with unittest.TestCase().assertRaises(psycopg.Error):
                provision_on_connection(c,'ci-only-not-production-long','FakeAdminPass123',True,'rf_members_ci')
            assert c.execute("SELECT to_regnamespace('rankfolio_members') IS NULL").fetchone()[0]
            assert not c.execute("SELECT 1 FROM pg_roles WHERE rolname='rankfolio_members_login'").fetchone()
            c.execute("DELETE FROM rankfolio.broker_connection WHERE owner_id='second-fake-owner'")
            provision_on_connection(c,'ci-only-not-production-long','FakeAdminPass123',True,'rf_members_ci')
            assert c.execute("SELECT has_database_privilege('rankfolio_members_login',current_database(),'CONNECT')").fetchone()[0]
            c.execute('REVOKE CONNECT ON DATABASE rf_members_ci FROM rankfolio_members_login')
            assert not c.execute("SELECT has_database_privilege('rankfolio_members_login',current_database(),'CONNECT')").fetchone()[0]
            repair_connect_on_connection(c,'rf_members_ci')
            assert c.execute("SELECT has_database_privilege('rankfolio_members_login',current_database(),'CONNECT')").fetchone()[0]
            with unittest.TestCase().assertRaises(RuntimeError):
                provision_on_connection(c,'ci-only-not-production-long','FakeAdminPass123',True,'rf_members_ci')
        cls.store=PostgresStore(MEMBER_DSN)
        cls.store.bootstrap('FakeAdminPass123')

    def test_actual_projection_and_permissions(self):
        rows={r['symbol']:r for r in self.store.live_rows()}
        self.assertEqual(set(rows),{'AAA','BBB','CCC'})
        self.assertEqual(rows['AAA']['pnl'],10.0)
        self.assertIsNone(rows['BBB']['entry']);self.assertIsNone(rows['BBB']['pnl'])
        self.assertIsNone(rows['CCC']['pnl']);self.assertEqual(rows['CCC']['markStatus'],'Last recorded / stale')
        self.assertNotIn('owner_id',rows['AAA']);self.assertNotIn('quantity',rows['AAA'])
        for query in ('SELECT * FROM rankfolio.routing_intent','UPDATE rankfolio.routing_intent SET side=side','SELECT * FROM rankfolio_members.share_config'):
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with psycopg.connect(MEMBER_DSN) as db:db.execute(query)
        with psycopg.connect(ADMIN_DSN) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM rankfolio.routing_intent').fetchone()[0],7)

    def test_accounts_sessions_and_audit(self):
        self.assertFalse(self.store.bootstrap('AnotherFakePass123'))
        self.store.create(ADMIN,'reader2','ReadOnlyPass123')
        token=self.store.login('reader2','ReadOnlyPass123','203.0.113.1','Unknown')
        self.assertIsNotNone(token);self.assertEqual(self.store.session(token)['role'],'reader')
        _,logs=self.store.admin_data(ADMIN)
        self.assertEqual(logs[0]['username'],'reader2')
        self.store.change(ADMIN,'reader2','disable');self.assertIsNone(self.store.session(token))
        with self.assertRaises(PermissionError):self.store.create('reader2','rogue','ReaderPass123')

    def test_z_admin_rotation(self):
        token=self.store.login(ADMIN,'FakeAdminPass123','203.0.113.1','Unknown')
        self.assertIsNotNone(token)
        self.store.create(ADMIN,'reader3','ReadOnlyPass123')
        reader=self.store.login('reader3','ReadOnlyPass123','203.0.113.1','Unknown')
        self.store.rotate_admin_password(ADMIN,token,'FakeAdminPass123','NewFakeAdminPass123','NewFakeAdminPass123','203.0.113.1')
        self.assertIsNone(self.store.session(token))
        self.assertIsNotNone(self.store.session(reader))
        self.assertIsNone(self.store.login(ADMIN,'FakeAdminPass123','203.0.113.1','Unknown'))
        self.assertIsNotNone(self.store.login(ADMIN,'NewFakeAdminPass123','203.0.113.1','Unknown'))

if __name__=='__main__':unittest.main()
