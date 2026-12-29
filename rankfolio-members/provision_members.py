"""One-time operator-run secure provisioning.

Run only from an authorized trusted terminal with access to the existing
database. Credentials are entered using getpass, never command-line arguments.
Do not run automatically from the public web service.
"""
from getpass import getpass
from pathlib import Path
import sys
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from member_portal import password_hash

DB_NAME='amanda_realtor_db'
LOGIN='rankfolio_members_login'
ROOT=Path(__file__).resolve().parent

def confirmed_password(prompt,minimum):
    value=getpass(prompt)
    if len(value)<minimum or len(value)>128:
        raise ValueError(f'Password must contain {minimum}–128 characters.')
    if getpass('Confirm password: ')!=value:raise ValueError('Passwords did not match.')
    return value

def check_dsn(dsn):
    cfg=conninfo_to_dict(dsn)
    if cfg.get('dbname')!=DB_NAME or not cfg.get('host') or cfg.get('sslmode') not in ('require','verify-ca','verify-full'):
        raise ValueError('Use the exact existing database URL with TLS enabled.')
    return dsn

def migration_body(filename):
    source=(ROOT/filename).read_text()
    lines=source.splitlines()
    if lines.count('BEGIN;')!=1 or lines.count('COMMIT;')!=1:
        raise RuntimeError('Unexpected migration transaction framing.')
    return '\n'.join(line for line in lines if line not in ('BEGIN;','COMMIT;'))

def provision_on_connection(conn,member_password,admin_password,share=False,expected_db=DB_NAME):
    if not 24<=len(member_password)<=128 or not 6<=len(admin_password)<=128:
        raise ValueError('Password length is outside the allowed range.')
    hashed=password_hash(admin_password)
    with conn.transaction():
        conn.execute("SET LOCAL lock_timeout='2s'")
        conn.execute("SET LOCAL statement_timeout='10s'")
        if not conn.execute("SELECT pg_try_advisory_xact_lock(6374482199012111)").fetchone()[0]:
            raise RuntimeError('Another member migration is running.')
        check=conn.execute("SELECT current_database(), to_regclass('rankfolio.routing_intent') IS NOT NULL, (SELECT rolcreaterole FROM pg_roles WHERE rolname=current_user)").fetchone()
        if check!=(expected_db,True,True):
            raise RuntimeError('Unexpected database or insufficient privileges.')
        if conn.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('rankfolio_members_access','rankfolio_members_login')) OR EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='rankfolio_members')").fetchone()[0]:
            raise RuntimeError('Member schema or role already exists; stop for review.')
        conn.execute(migration_body('001_member_schema.sql'))
        conn.execute(sql.SQL('CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS IN ROLE rankfolio_members_access').format(sql.Identifier(LOGIN)))
        unexpected=conn.execute("""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE c.relkind IN ('r','v','m','p') AND left(n.nspname,3)<>'pg_'
              AND n.nspname NOT IN ('information_schema','rankfolio_members')
              AND NOT (n.nspname='public' AND c.relname IN ('pg_stat_statements','pg_stat_statements_info'))
              AND has_schema_privilege(%s,n.oid,'USAGE')
              AND (has_table_privilege(%s,c.oid,'SELECT') OR has_table_privilege(%s,c.oid,'INSERT')
                 OR has_table_privilege(%s,c.oid,'UPDATE') OR has_table_privilege(%s,c.oid,'DELETE'))""",(LOGIN,)*5).fetchone()[0]
        if unexpected:raise RuntimeError('Unexpected inherited access; all migration work rolled back.')
        if conn.execute("SELECT has_table_privilege(%s,'rankfolio_members.share_config','SELECT') OR has_table_privilege(%s,'rankfolio_members.share_config','UPDATE')",(LOGIN,LOGIN)).fetchone()[0]:
            raise RuntimeError('Unexpected share-config access; migration rolled back.')
        verifier=conn.pgconn.encrypt_password(member_password.encode(),LOGIN.encode(),b'scram-sha-256').decode()
        conn.execute(sql.SQL('ALTER ROLE {} LOGIN PASSWORD {}').format(sql.Identifier(LOGIN),sql.Literal(verifier)))
        conn.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(sql.Identifier(expected_db),sql.Identifier(LOGIN)))
        conn.execute("INSERT INTO rankfolio_members.users(username,password_hash,role,active,created) VALUES ('pbraza',%s,'admin',1,extract(epoch FROM now())::bigint)",(hashed,))
        if share:
            conn.execute(migration_body('002_enable_live_sharing.sql'))
        if conn.execute("SELECT count(*) FROM rankfolio_members.users WHERE username='pbraza' AND role='admin' AND active=1").fetchone()[0]!=1:
            raise RuntimeError("Admin initialization could not be verified.")
        conn.execute("SELECT symbol FROM rankfolio_members.member_open_orders LIMIT 0")

def provision(dsn,member_password,admin_password,share=False):
    with psycopg.connect(check_dsn(dsn),connect_timeout=5,autocommit=True) as conn:
        if conn.execute('SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()').fetchone()!=(True,):
            raise RuntimeError('Database connection must use TLS.')
        provision_on_connection(conn,member_password,admin_password,share)

def repair_connect_on_connection(conn,expected_db=DB_NAME):
    """Repair only the dedicated role's CONNECT privilege on the intended DB."""
    with conn.transaction():
        conn.execute("SET LOCAL lock_timeout='2s'")
        conn.execute("SET LOCAL statement_timeout='10s'")
        if conn.execute("SELECT current_database()").fetchone()!=(expected_db,):
            raise RuntimeError('Wrong database')
        role=conn.execute("SELECT rolcanlogin AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls FROM pg_roles WHERE rolname=%s",(LOGIN,)).fetchone()
        if role!=(True,):
            raise RuntimeError('Unexpected role')
        if conn.execute("SELECT pg_has_role(%s,'rankfolio_members_access','MEMBER'), has_table_privilege(%s,'rankfolio.routing_intent','SELECT,INSERT,UPDATE,DELETE'), has_table_privilege(%s,'rankfolio.broker_connection','SELECT,INSERT,UPDATE,DELETE'), has_table_privilege(%s,'rankfolio_members.share_config','SELECT,INSERT,UPDATE,DELETE')",(LOGIN,)*4).fetchone()!=(True,False,False,False):
            raise RuntimeError('Unexpected grants')
        if conn.execute("SELECT count(*) FROM rankfolio_members.users WHERE username='pbraza' AND role='admin' AND active=1").fetchone()!=(1,):
            raise RuntimeError('Admin missing')
        conn.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(sql.Identifier(expected_db),sql.Identifier(LOGIN)))
        if conn.execute("SELECT has_database_privilege(%s,current_database(),'CONNECT')",(LOGIN,)).fetchone()!=(True,):
            raise RuntimeError('CONNECT grant not verified')

def repair_connect(dsn):
    with psycopg.connect(check_dsn(dsn),connect_timeout=5,autocommit=True) as conn:
        if conn.execute('SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()').fetchone()!=(True,):
            raise RuntimeError('TLS required')
        repair_connect_on_connection(conn)

def main():
    print('RankFolio member provisioning (isolated schema only).')
    if input('Confirm current backup is available and type RANKFOLIO to proceed: ').strip()!='RANKFOLIO':
        print('No changes made.');return
    dsn=getpass('Existing Render database administrator URL (TLS; hidden): ')
    member=confirmed_password('New restricted database-role password (24+ characters): ',24)
    admin=confirmed_password('Initial pbraza password (6+ characters; preferably much longer): ',6)
    share=input('Enable the sanitized tracked-order sharing view for readers? Type YES to enable: ').strip()=='YES'
    try:
        provision(dsn,member,admin,share)
    except Exception as exc:
        # Do not print exception contents: a connection error may include details.
        print('Provisioning stopped. Inspect the isolated member schema and role before retrying. Error class:',type(exc).__name__,file=sys.stderr)
        sys.exit(1)
    print('Member schema and dedicated login provisioned. Existing pbraza, if any, was not replaced.')
    print('Configure the member service using the restricted internal database URL, never the administrator URL.')
    print('No credentials were printed.')

if __name__=='__main__':main()
