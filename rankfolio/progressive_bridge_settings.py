"""Owner-controlled market-data permission, isolated from trading settings.
The logged-in owner can authorize read-only scanner history for a personal
single-account deployment. No brokerage credential is copied or refreshed.
"""
import hmac, re, subprocess
from urllib.parse import parse_qs

PATH='/api/schwab/progressive-settings'
ORIGIN='https://rankfolio-quotes.onrender.com'
OWNER=re.compile(r'[a-f0-9]{64}')
TABLE='rankfolio.progressive_bridge_binding'

def valid_owner(owner):return isinstance(owner,str) and bool(OWNER.fullmatch(owner))

def current_owner(sql):
    # No schema creation/read-write work in the bridge request path.
    if sql("SELECT to_regclass('rankfolio.progressive_bridge_binding') IS NOT NULL;") != 't':return None
    # This is a global scanner. Do not choose one of several account owners.
    owner=sql("""SELECT b.owner_id FROM rankfolio.progressive_bridge_binding b
      JOIN rankfolio.broker_connection c ON c.owner_id=b.owner_id
      WHERE b.slot=1 AND b.authorized AND NOT c.reconnect_required
      AND (SELECT count(*) FROM rankfolio.broker_connection)=1;""")
    return owner if valid_owner(owner) else None

def authorize(sql,owner):
    if not valid_owner(owner):raise ValueError('Invalid owner')
    # New table only; does not modify a trade, position, grant, or strategy table.
    sql("""CREATE TABLE IF NOT EXISTS rankfolio.progressive_bridge_binding (
      slot integer PRIMARY KEY CHECK (slot=1), owner_id text NOT NULL,
      authorized boolean NOT NULL DEFAULT false, updated_at timestamptz NOT NULL DEFAULT now());""")
    # Atomic ownership gate, including on conflict. Never overwrite another owner.
    return sql(f"""INSERT INTO {TABLE}(slot,owner_id,authorized)
      SELECT 1,'{owner}',true FROM rankfolio.broker_connection c
      WHERE c.owner_id='{owner}' AND NOT c.reconnect_required
      AND (SELECT count(*) FROM rankfolio.broker_connection)=1
      ON CONFLICT(slot) DO UPDATE SET authorized=true,updated_at=now()
      WHERE {TABLE.split('.')[1]}.owner_id=excluded.owner_id
      RETURNING 1;""")=='1'

def revoke(sql,owner):
    if not valid_owner(owner):raise ValueError('Invalid owner')
    if sql("SELECT to_regclass('rankfolio.progressive_bridge_binding') IS NOT NULL;") != 't':return
    sql(f"UPDATE {TABLE} SET authorized=false,updated_at=now() WHERE slot=1 AND owner_id='{owner}';")

def dashboard(handler,*,identity=None,digest=None,sql=None,page=None):
    if None in (identity,digest,sql,page):
        from broker_settings import identity as existing_identity, digest as existing_digest, sql as existing_sql, page as existing_page
        identity=identity or existing_identity;digest=digest or existing_digest;sql=sql or existing_sql
        # no-referrer causes native same-origin form POSTs to send Origin: null.
        # Preserve exact-origin and device-bound CSRF checks; never send a
        # referrer to other origins.
        page=page or (lambda h,status,body:existing_page(h,status,body,referrer_policy='same-origin'))
    try:
        session=identity(handler,renew=False)
        if not session:return page(handler,401,'<p>Connect to Schwab using your existing account.</p><a href="/api/schwab/connect">Connect Schwab</a>')
        owner,_,device=session
        if not valid_owner(owner):return page(handler,403,'Invalid account session.')
        csrf=digest('progressive-bridge-form',owner+':'+device)
        note=''
        if handler.command=='POST':
            if handler.headers.get('Origin')!=ORIGIN:return page(handler,403,'Origin rejected.')
            n=int(handler.headers.get('Content-Length','0'))
            if not 0<n<=2048:return page(handler,400,'Invalid form.')
            fields=parse_qs(handler.rfile.read(n).decode(),max_num_fields=4)
            if not hmac.compare_digest(fields.get('csrf',[''])[0],csrf):return page(handler,403,'Reload the form and try again.')
            if fields.get('action')==['authorize'] and fields.get('consent')==['on']:
                if not authorize(sql,owner):return page(handler,409,'Could not bind the scanner: exactly one connected account is required, and another owner cannot be replaced.')
                note='<p role="status">Read-only scanner market-data access authorized.</p>'
            elif fields.get('action')==['revoke']:
                revoke(sql,owner);note='<p role="status">Read-only scanner market-data access revoked.</p>'
            else:return page(handler,400,'Choose an action and acknowledge data access.')
        bound=current_owner(sql)==owner
        body=note+'<h2>Progressive scoring source</h2><p>Live scanner source: existing production grades. Real-money progressive activation is not enabled by this control.</p>'
        body+=('<p>Market-data bridge permission: authorized.</p>' if bound else '<p>Market-data bridge permission: not authorized.</p>')
        body+=f'<form method="post" action="{PATH}"><input type="hidden" name="csrf" value="{csrf}">'
        if bound:body+='<button name="action" value="revoke">Revoke read-only access</button>'
        else:body+='<label><input type="checkbox" name="consent" required> Allow the existing scanner to read Schwab price history using my connected account. No order authority is added.</label><button name="action" value="authorize">Authorize scanner market data</button>'
        body+='</form><p>Live progressive selection remains locked until the data, capacity and strategy integration requirements pass.</p><a href="/api/schwab/settings">Back to trading settings</a>'
        return page(handler,200,body)
    except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError):return page(handler,503,'Progressive settings temporarily unavailable.')
