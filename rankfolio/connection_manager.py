"""Owner-scoped Schwab authorization monitoring. No submission/cancel operations."""
import hashlib
import html
import json
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from broker_settings import sql

WEEK=7*86400
EASTERN=ZoneInfo('America/New_York')
HEX=re.compile(r'[a-f0-9]{64}')

def checked(value):
    if not isinstance(value,str) or not HEX.fullmatch(value):raise ValueError('Invalid device or owner')
    return value

def status(owner,key=None):
    checked(owner)
    bound=f"""EXISTS(SELECT 1 FROM rankfolio.connection_alert_device a JOIN rankfolio.remembered_device d ON d.token_hash=a.device_key
        WHERE a.owner_id=b.owner_id AND d.owner_id=b.owner_id AND a.enabled AND d.expires_at>now()
          AND a.device_key='{checked(key)}')""" if key else 'false'
    row=json.loads(sql(f"""SELECT json_build_object('authorizedAt',extract(epoch FROM authorized_at)::bigint,
        'estimatedExpiresAt',extract(epoch FROM authorized_at)::bigint+{WEEK},
        'accessExpiresAt',extract(epoch FROM access_expires_at)::bigint,
        'lastRefreshAt',extract(epoch FROM last_token_refresh_at)::bigint,
        'lastVerifiedAt',extract(epoch FROM last_account_read)::bigint,
        'reconnectRequired',reconnect_required,'alertsBound',{bound})
        FROM rankfolio.broker_connection b WHERE owner_id='{owner}';""") or '{}')
    return row

def settings_markup(info):
    def fmt(t):
        return datetime.fromtimestamp(t,EASTERN).strftime('%b %d, %Y %I:%M %p ET') if t else 'Not recorded'
    expires=info.get('estimatedExpiresAt')
    remaining=max(0,expires-int(time.time())) if expires else None
    countdown=('Not recorded; renew once to start countdown.' if remaining is None else
               'Renewal due' if remaining==0 else f'{remaining//86400}d {remaining%86400//3600}h {remaining%3600//60}m')
    label='Reauthorization required' if info.get('reconnectRequired') else ('Verified recently' if info.get('lastVerifiedAt') and time.time()-info['lastVerifiedAt']<900 else 'Awaiting account verification')
    return f"""<fieldset id="schwab-connection"><legend>Schwab Connection Manager</legend>
      <p><strong>{label}</strong></p><p>Estimated weekly authorization remaining: <strong>{countdown}</strong><br>
      Last authorization: {fmt(info.get('authorizedAt'))}<br>Estimated renewal deadline: {fmt(expires)}<br>Last access-token refresh: {fmt(info.get('lastRefreshAt'))}<br>
      Last verified account read: {fmt(info.get('lastVerifiedAt'))}</p>
      <p>Access tokens refresh automatically. Schwab may require weekly sign-in. A rejected grant pauses new orders; existing brokerage orders are not canceled. After verified reauthorization, the saved trading settings and reconciliation worker resume.</p>
      <p><a href="/api/schwab/connect">Renew Schwab authorization</a> · <a href="/api/schwab/settings#schwab-connection">Refresh connection status</a></p>
      <p>Renewal push alerts: {'Registered for this device' if info.get('alertsBound') else 'Open RankFolio on your Home Screen, enable notifications and visit Trading Settings to register this device.'} Reminders are sent at about 48, 24 and 2 hours before the estimated deadline, plus a Sunday evening renewal check when appropriate.</p></fieldset>"""

def bind(owner,key,device,enabled):
    from push_registry import db
    owner,key=checked(owner),checked(key)
    if not isinstance(device,dict) or type(enabled) is not bool:raise ValueError('Invalid notification preference')
    endpoint,auth=device.get('endpoint'),device.get('auth')
    if not isinstance(endpoint,str) or not isinstance(auth,str) or len(endpoint)>3000 or len(auth)>100:raise ValueError('Invalid subscription')
    ident=hashlib.sha256((endpoint+auth).encode()).hexdigest()
    with db() as con:
        row=con.execute('select enabled from devices where id=?',(ident,)).fetchone()
    if enabled and (not row or not row[0]):return {'bound':False}
    result=sql(f"""INSERT INTO rankfolio.connection_alert_device(device_id,owner_id,device_key,enabled)
      SELECT '{ident}', '{owner}', '{key}', {str(enabled).lower()} FROM rankfolio.remembered_device
      WHERE token_hash='{key}' AND owner_id='{owner}' AND expires_at>now()
      ON CONFLICT(device_id) DO UPDATE SET owner_id=excluded.owner_id,device_key=excluded.device_key,enabled=excluded.enabled,
      bound_at=CASE WHEN connection_alert_device.owner_id=excluded.owner_id AND connection_alert_device.enabled=excluded.enabled
        THEN connection_alert_device.bound_at ELSE now() END RETURNING device_id;""")
    return {'bound':bool(result) and enabled}

def bind_request(handler):
    from schwab_card_quotes import ORIGIN,ERRORS,TOKEN,quote_owner,reply
    if handler.headers.get('Origin')!=ORIGIN:return reply(handler,403,{'error':'Origin rejected'})
    auth=handler.headers.get('Authorization','')
    try:
        token=auth.removeprefix('Bearer ')
        owner=quote_owner(token,int(time.time())) if auth.startswith('Bearer ') else None
        if not owner:return reply(handler,401,{'error':'Connect Schwab'})
        size=int(handler.headers.get('Content-Length','0'))
        if not 0<size<=6000:return reply(handler,400,{'error':'Invalid request'})
        req=json.loads(handler.rfile.read(size))
        return reply(handler,200,bind(owner,TOKEN.fullmatch(token)[1],req.get('device'),req.get('enabled')))
    except ERRORS:return reply(handler,503,{'error':'Connection alert registration unavailable'})

def events(row,now):
    """One current reminder threshold; never fabricate a legacy grant expiry."""
    generation=row.get('authorizedAt') or 'legacy'
    if row.get('reconnectRequired'):
        return [('expired',row.get('reconnectAt') or generation,'Schwab authorization required','Renew in RankFolio. New entries are paused; check existing orders in Schwab.')]
    out=[]
    restored=row.get('reauthorizedAt')
    if restored and 0<=now-restored<=86400:
        out.append(('restored',restored,'Schwab connection restored','Authorization verified. Saved trading settings remain in effect.'))
    if isinstance(generation,int):
        remaining=generation+WEEK-now
        if remaining<=0:
            out.append(('due',generation,'Schwab renewal due','Renew authorization now to avoid interrupted trading access.'))
        elif remaining<=2*3600:
            out.append(('2h',generation,'Schwab renewal reminder','Estimated authorization expiry within 2 hours. Renew in RankFolio.'))
        elif remaining<=24*3600:
            out.append(('24h',generation,'Schwab renewal reminder','Estimated authorization expiry within 24 hours. Renew in RankFolio.'))
        elif remaining<=48*3600:
            out.append(('48h',generation,'Schwab renewal reminder','Estimated authorization expiry within 48 hours. Renew in RankFolio.'))
    # Sunday evening reminder when the upcoming market week could outlast
    # the current authorization (or the existing grant date is unknown).
    local=datetime.fromtimestamp(now,EASTERN)
    if local.weekday()==6 and local.hour>=18 and not any(x[0] in ('due','2h','24h','48h') for x in out):
        if generation=='legacy' or now-generation>=2*86400:
            out.append(('sunday',local.date().isoformat(),'Schwab weekly renewal check','Renew before the trading week begins to reduce interruption risk.'))
    return out

def notify():
    from push_registry import db,deliver
    bindings=json.loads(sql("""SELECT coalesce(json_agg(x),'[]') FROM (
      SELECT a.device_id,a.owner_id,extract(epoch FROM b.authorized_at)::bigint AS "authorizedAt",
             extract(epoch FROM b.reconnect_at)::bigint AS "reconnectAt",
             extract(epoch FROM b.reauthorized_at)::bigint AS "reauthorizedAt",
             b.reconnect_required AS "reconnectRequired"
      FROM rankfolio.connection_alert_device a JOIN rankfolio.remembered_device d ON d.token_hash=a.device_key AND d.owner_id=a.owner_id
      JOIN rankfolio.broker_connection b ON b.owner_id=a.owner_id
      WHERE a.enabled AND d.expires_at>now()) x;""") or '[]')
    for row in bindings:
        ident,owner=checked(row['device_id']),checked(row['owner_id'])
        with db() as con:
            sub=con.execute('select value,enabled from devices where id=?',(ident,)).fetchone()
        if not sub or not sub[1]:continue
        for kind,epoch,title,body in events(row,int(time.time())):
            event='schwab-auth/'+kind+'/'+hashlib.sha256(f'{owner}:{epoch}:{kind}'.encode()).hexdigest()[:24]
            # Persistent claim, only while the same owner/device session is still active.
            claim=sql(f"""INSERT INTO rankfolio.connection_alert_delivery(device_id,event_id)
              SELECT a.device_id,'{event}' FROM rankfolio.connection_alert_device a JOIN rankfolio.remembered_device d ON d.token_hash=a.device_key
              WHERE a.device_id='{ident}' AND a.owner_id='{owner}' AND d.owner_id='{owner}' AND a.enabled AND d.expires_at>now()
              ON CONFLICT(device_id,event_id) DO UPDATE SET attempted_at=now()
               WHERE connection_alert_delivery.sent_at IS NULL AND connection_alert_delivery.attempted_at<now()-interval '5 minutes'
              RETURNING device_id;""")
            if not claim:continue
            result=deliver(ident,json.loads(sub[0]),dict(id=event,title=title,body=body))
            if 200<=result<300:
                sql(f"UPDATE rankfolio.connection_alert_delivery SET sent_at=now() WHERE device_id='{ident}' AND event_id='{event}';")
            elif result in (404,410):
                sql(f"UPDATE rankfolio.connection_alert_device SET enabled=false WHERE device_id='{ident}' AND owner_id='{owner}';")
    # Expired reminders are retained for dedup through their authorization lifecycle.
    sql("DELETE FROM rankfolio.connection_alert_delivery WHERE attempted_at<now()-interval '30 days';")

def monitor():
    from order_worker import broker_for,account_state,current_grant_config,unpack
    # Ordinary routing checks remain unchanged. Only supplement stale verification
    # or imminent short-token expiry using the existing locked refresh path.
    owners=json.loads(sql("""SELECT coalesce(json_agg(x),'[]') FROM (
      SELECT owner_id,access_expires_at IS NULL AS unknown_access_expiry,(last_account_read IS NULL OR last_account_read<now()-interval '10 minutes') AS verify
      FROM rankfolio.broker_connection WHERE NOT reconnect_required
      AND (access_expires_at IS NULL OR access_expires_at<now()+interval '90 seconds'
        OR last_account_read IS NULL OR last_account_read<now()-interval '10 minutes')) x;""") or '[]')
    for item in owners:
        try:
            owner=checked(item['owner_id'])
            broker=broker_for(item)
            if item.get('unknown_access_expiry'):
                latest=current_grant_config(owner)
                if latest:
                    grant=unpack(latest['cipher'])
                    expiry=int(grant['received_at'])+int(grant['expires_in'])
                    sql(f"UPDATE rankfolio.broker_connection SET access_expires_at=to_timestamp({expiry}) WHERE owner_id='{owner}' AND access_expires_at IS NULL AND encrypted_credentials=decode('{latest['cipher']}','hex');")
            if item['verify']:
                account_state(broker)
                sql(f"UPDATE rankfolio.broker_connection SET last_account_read=now() WHERE owner_id='{owner}' AND NOT reconnect_required;")
        except Exception as error:
            print('Schwab connection monitor retry:',type(error).__name__,flush=True)

def run():
    print('Schwab authorization monitor started',flush=True)
    while True:
        for task in (monitor,notify):
            try:task()
            except Exception as error:print('Schwab connection manager retry:',type(error).__name__,flush=True)
        time.sleep(60)
