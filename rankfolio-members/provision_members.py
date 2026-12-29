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

def provision(dsn,member_password,admin_password,share=False):
    # Hash pbraza password before database work; never write clear text.
    hashed=password_hash(admin_password)
    with psycopg.connect(check_dsn(dsn),connect_timeout=5,autocommit=True) as conn:
        check=conn.execute("SELECT current_database(), to_regclass('rankfolio.routing_intent') IS NOT NULL, (SELECT rolcreaterole FROM pg_roles WHERE rolname=current_user)").fetchone()
        if check!=(DB_NAME,True,True):raise RuntimeError('Unexpected database or insufficient privileges.')
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s",(LOGIN,)).fetchone():
            raise RuntimeError('Runtime login already exists; use reviewed recovery, never replace it automatically.')
        conn.execute((ROOT/'001_member_schema.sql').read_text())
        with conn.transaction():
            conn.execute('SET LOCAL lock_timeout = \'2s\'')
            conn.execute('SET LOCAL statement_timeout = \'15s\'')
            conn.execute(sql.SQL('CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS IN ROLE rankfolio_members_access').format(sql.Identifier(LOGIN)))
            # Stop rather than granting or revoking unrelated application access.
            unexpected=conn.execute("""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE c.relkind IN ('r','v','m','p') AND n.nspname NOT LIKE 'pg_%'
              AND n.nspname NOT IN ('information_schema','rankfolio_members')
              AND NOT (n.nspname='public' AND c.relname IN ('pg_stat_statements','pg_stat_statements_info'))
              AND has_schema_privilege(%s,n.oid,'USAGE')
              AND (has_table_privilege(%s,c.oid,'SELECT') OR has_table_privilege(%s,c.oid,'INSERT')
                 OR has_table_privilege(%s,c.oid,'UPDATE') OR has_table_privilege(%s,c.oid,'DELETE'))""",(LOGIN,)*5).fetchone()[0]
            if unexpected:raise RuntimeError('Unexpected inherited access; role creation rolled back.')
            if conn.execute("SELECT has_table_privilege(%s,'rankfolio_members.share_config','SELECT') OR has_table_privilege(%s,'rankfolio_members.share_config','UPDATE')",(LOGIN,LOGIN)).fetchone()[0]:
                raise RuntimeError('Unexpected share-config access; role creation rolled back.')
            verifier=conn.pgconn.encrypt_password(member_password.encode(),LOGIN.encode(),b'scram-sha-256').decode()
            conn.execute(sql.SQL('ALTER ROLE {} LOGIN PASSWORD {}').format(sql.Identifier(LOGIN),sql.Literal(verifier)))
            conn.execute("INSERT INTO rankfolio_members.users(username,password_hash,role,active,created) VALUES ('pbraza',%s,'admin',1,extract(epoch FROM now())::bigint) ON CONFLICT(username) DO NOTHING",(hashed,))
        if share:
            conn.execute((ROOT/'002_enable_live_sharing.sql').read_text())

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
