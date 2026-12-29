"""Production PostgreSQL adapter for the isolated member portal.
The service uses a limited LOGIN role provisioned by a database administrator.
It cannot create schemas, grant access, or write to trading tables.
"""
from contextlib import contextmanager
from decimal import Decimal
import os
import time
import secrets
import psycopg
from psycopg.rows import dict_row
from member_portal import Store, App, password_hash, password_matches
from geoip_bootstrap import configure as configure_geoip


class DB:
    """Translate fixed internal qmark queries to psycopg placeholders."""
    def __init__(self, conn):
        self.conn = conn
    def execute(self, query, args=None):
        return self.conn.execute(query.replace('?', '%s'), args or ())


class PostgresStore(Store):
    integrity_errors = (psycopg.errors.UniqueViolation,)

    def __init__(self, dsn, clock=time.time, hash_fn=password_hash, match_fn=password_matches):
        self.dsn, self.clock = dsn, clock
        self.hash_fn, self.match_fn = hash_fn, match_fn
        self.dummy_hash = hash_fn(secrets.token_urlsafe(24))
        # No schema creation on boot. Never silently use a different schema.
        with self.db() as db:
            db.execute('SELECT username FROM users LIMIT 1')
            db.execute('SELECT symbol FROM member_open_orders LIMIT 0')

    @contextmanager
    def db(self):
        # One synchronous worker opens one short connection per operation.
        # Limit lock and statement durations; pin schema before every query.
        with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5,
                             options='-c search_path=rankfolio_members,pg_catalog -c statement_timeout=3000 -c lock_timeout=1500') as c:
            yield DB(c)

    def begin_write(self, db):
        # Isolated transaction lock; does not take any trading-table lock.
        db.execute('SELECT pg_advisory_xact_lock(17398, 8721)')

    def live_rows(self):
        with self.db() as db:
            rows = db.execute('SELECT symbol,strategy,entry_price,mark_price,pnl_pct,mark_ms,mark_status FROM member_open_orders ORDER BY symbol,strategy LIMIT 300').fetchall()
        def num(x):
            return float(x) if isinstance(x, Decimal) else x
        return [dict(symbol=r['symbol'],strategy=r['strategy'],entry=num(r['entry_price']),
                     mark=num(r['mark_price']),pnl=num(r['pnl_pct']),
                     markAt=r['mark_ms']/1000 if r['mark_ms'] else None,
                     markStatus=r['mark_status']) for r in rows]


def create_app():
    store = PostgresStore(os.environ['RF_MEMBER_DATABASE_URL'])
    # No insecure fallback credential. Existing pbraza is not replaced.
    store.bootstrap(os.environ.get('RF_ADMIN_BOOTSTRAP_PASSWORD'))
    return App(store, os.environ['RF_MEMBER_ORIGIN'], actual=store.live_rows,
               trusted=[x.strip() for x in os.environ.get('RF_TRUSTED_PROXY_CIDRS','').split(',') if x.strip()],
               geo_db=configure_geoip(),edge_verified=os.environ.get('RF_RENDER_EDGE_VERIFIED')=='1',
               probe_enabled=os.environ.get('RF_INGRESS_PROBE_ENABLED')=='1')
