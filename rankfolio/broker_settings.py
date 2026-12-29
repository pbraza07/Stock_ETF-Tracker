"""Schwab authorization storage and first-party account settings."""
import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import subprocess
import time
from decimal import Decimal, InvalidOperation
from http.cookies import SimpleCookie
from urllib.parse import parse_qs
from v2_risk import parse_limits

PATH = '/api/schwab/settings'
ORIGIN = 'https://rankfolio-quotes.onrender.com'
SECTORS = ('Basic Materials', 'Consumer Discretionary', 'Consumer Staples', 'Energy',
           'Finance', 'Health Care', 'Industrials', 'Real Estate', 'Technology',
           'Telecommunications', 'Utilities')

def secret():
    return bytes.fromhex(os.environ['RF_BROKER_STORAGE_KEY'])

def digest(purpose, value):
    return hmac.new(secret(), (purpose + ':' + value).encode(), hashlib.sha256).hexdigest()

def seal(value):
    # The versioned envelope contains nonce, authentication tag and ciphertext.
    script = """const c=require('node:crypto'),fs=require('node:fs');
const iv=c.randomBytes(12), key=Buffer.from(process.env.RF_BROKER_STORAGE_KEY,'hex');
const cipher=c.createCipheriv('aes-256-gcm',key,iv);
const data=Buffer.concat([cipher.update(fs.readFileSync(0)),cipher.final()]);
process.stdout.write(Buffer.concat([Buffer.from([1]),iv,cipher.getAuthTag(),data]).toString('hex'));"""
    return subprocess.run(['node','-e',script], input=json.dumps(value), text=True,
                          capture_output=True, check=True, timeout=5).stdout

def sql(statement):
    result = subprocess.run(['psql','--dbname',os.environ['DATABASE_URL'],'-XqAt',
                             '--set','ON_ERROR_STOP=1'],input=statement,text=True,
                            capture_output=True,check=True,timeout=12)
    return result.stdout.strip()

def persist(tokens, account):
    if not tokens.get('refresh_token') or not tokens.get('access_token'):
        raise ValueError('Incomplete grant')
    account_hash = account['hashValue']
    if not account_hash:
        raise ValueError('Empty account')
    owner = digest('account', account_hash)
    expires=int(tokens['expires_in'])
    if not 0<expires<=86400:raise ValueError('Invalid access token lifetime')
    received=int(time.time())
    encrypted = seal(dict(tokens, received_at=received))
    encrypted_hash = seal(account_hash)
    sql(f"""INSERT INTO rankfolio.broker_connection
        (owner_id,encrypted_credentials,encrypted_account_hash,last_account_read,authorized_at,access_expires_at,last_token_refresh_at)
        VALUES ('{owner}',decode('{encrypted}','hex'),decode('{encrypted_hash}','hex'),now(),to_timestamp({received}),to_timestamp({received+expires}),now())
        ON CONFLICT(owner_id) DO UPDATE SET encrypted_credentials=excluded.encrypted_credentials,
        encrypted_account_hash=excluded.encrypted_account_hash,last_account_read=now(),
        authorized_at=excluded.authorized_at,access_expires_at=excluded.access_expires_at,last_token_refresh_at=excluded.last_token_refresh_at,
        reauthorized_at=now(),reconnect_at=NULL,reconnect_required=false;""")
    return owner

DEVICE_SECONDS = 365 * 86400

def device_cookie(token, age=DEVICE_SECONDS):
    return f'__Host-rfowner={token}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age={age}'

def cookie(owner):
    token = secrets.token_hex(32)
    sql(f"""INSERT INTO rankfolio.remembered_device (token_hash,owner_id,expires_at)
        VALUES ('{digest("device",token)}','{owner}',now()+interval '365 days');""")
    return device_cookie(token)

def identity(handler, *, renew=True):
    try:
        token = SimpleCookie(handler.headers.get('Cookie',''))['__Host-rfowner'].value
        if re.fullmatch('[0-9a-f]{64}',token):
            key = digest('device',token)
            if renew:
                owner = sql(f"""UPDATE rankfolio.remembered_device SET expires_at=now()+interval '365 days'
                    WHERE token_hash='{key}' AND expires_at>now() RETURNING owner_id;""")
            else:
                owner = sql(f"""SELECT owner_id FROM rankfolio.remembered_device
                    WHERE token_hash='{key}' AND expires_at>now();""")
            return (owner, device_cookie(token), key) if owner else None
        if not renew:
            return None
        # Upgrade a still-valid session issued by the previous release.
        owner, expiry, sig = token.split('.')
        if (re.fullmatch('[0-9a-f]{64}',owner) and int(expiry)>time.time()
                and hmac.compare_digest(sig,digest('session',owner+'.'+expiry))):
            header = cookie(owner)
            return owner, header, digest('device',SimpleCookie(header)['__Host-rfowner'].value)
    except (ValueError, KeyError):
        pass

def settings(owner, *, saved_only=False):
    value = sql(f"""SELECT json_build_object('v1_sim',v1_sim_at IS NOT NULL,'v2_sim',v2_sim_at IS NOT NULL,'v41_live',v41_live_enabled_at IS NOT NULL,'v41_sim',v41_sim,'mode',sizing_mode,'shares',shares,'dollars',dollars,
        'portfolio_risk_enabled',portfolio_risk_enabled,'v2_dollars',v2_dollars,'v2_max_exposure',v2_max_exposure,'v2_max_positions',v2_max_positions,
        'symbols',symbols,'sectors',sectors,'live',enabled_at IS NOT NULL,'versions',versions, 'v3_sim',v3_sim_enabled_at IS NOT NULL, 'v3_live',v3_live_enabled_at IS NOT NULL,'v4_live',v4_live_enabled_at IS NOT NULL,'v4_sim',v4_sim_enabled_at IS NOT NULL)
        FROM rankfolio.trading_settings WHERE owner_id='{owner}';""")
    if saved_only and not value:return None
    return json.loads(value) if value else dict(mode='shares',shares=1,dollars=10000,portfolio_risk_enabled=True,v2_dollars=5000,v2_max_exposure=20000,v2_max_positions=4,symbols=[],sectors=[],versions=['V2'],live=False,v3_sim=False,v3_live=False)

def save(owner, fields):
    selected=fields.get('v41_live')==['on']
    if selected and (fields.get('v41_controls')!=['1'] or
        (fields.get('v41_ack')!=['on'] and not settings(owner).get('v41_live'))):
        raise ValueError('V4.1 acknowledgement required')
    live41='now()' if selected else 'NULL'
    update41='TRUE' if fields.get('v41_controls')==['1'] else 'FALSE'
    update_portfolio_mode=fields.get('portfolio_risk_form')==['1']
    portfolio_enabled=fields.get('portfolio_risk_enabled')==['on'] if update_portfolio_mode else True
    update_risk=fields.get('v2_risk_form')==['1']
    v2_dollars,v2_max_exposure,v2_max_positions=parse_limits(fields) if update_risk else (5000,20000,4)
    mode = fields['mode'][0]
    shares = int(fields['shares'][0])
    dollars = Decimal(fields['dollars'][0])
    symbols = list(dict.fromkeys(s.upper().strip() for s in fields.get('symbols',[''])[0].split(',') if s.strip()))
    sectors = list(dict.fromkeys(fields.get('sector',[])))
    if (mode not in ('shares','dollars') or not 0<shares<=2147483647 or
        not dollars.is_finite() or not 0<dollars<=Decimal('999999999999.99') or dollars.as_tuple().exponent < -2 or
        any(not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,14}',s) for s in symbols) or
        any(s not in SECTORS for s in sectors)):
        raise ValueError('Invalid settings')
    def array(values):
        return 'ARRAY['+','.join("'"+s+"'" for s in values)+']::text[]'
    versions = list(dict.fromkeys(fields.get('version',[])))
    if any(v not in ('V1','V2') for v in versions): raise ValueError('Invalid strategy')
    enabled = 'now()' if fields.get('live')==['on'] else 'NULL'
    paper1='now()' if fields.get('v1_sim')==['on'] else 'NULL'
    paper2='now()' if fields.get('v2_sim')==['on'] else 'NULL'
    update12='TRUE' if fields.get('paper12_form')==['1'] else 'FALSE'
    sim = 'now()' if fields.get('v3_sim')==['on'] else 'NULL'
    v3 = 'now()' if fields.get('v3_live')==['on'] else 'NULL'
    adaptive = fields.get('v41_sim')==['on']
    paper4 = 'now()' if fields.get('v4_sim')==['on'] else 'NULL'
    live4 = 'now()' if fields.get('v4_live')==['on'] else 'NULL'
    if live4 != 'NULL' and not settings(owner).get('v4_live') and fields.get('v4_ack')!=['on']:
        raise ValueError('V4 live acknowledgement required')
    # A new real-money opt-in requires explicit acknowledgement; an existing opt-in persists.
    if v3 != 'NULL' and not settings(owner).get('v3_live') and fields.get('v3_ack')!=['on']:
        raise ValueError('V3 live acknowledgement required')
    sql(f"""INSERT INTO rankfolio.trading_settings AS s
        (owner_id,sizing_mode,shares,dollars,symbols,sectors,versions,enabled_at,v1_sim_at,v2_sim_at,v3_sim_enabled_at,v3_live_enabled_at,v4_sim_enabled_at,v4_live_enabled_at,v41_sim,v41_live_enabled_at,v2_dollars,v2_max_exposure,v2_max_positions,portfolio_risk_enabled)
        VALUES ('{owner}','{mode}',{shares},{dollars:f},{array(symbols)},{array(sectors)},{array(versions)},{enabled},{paper1},{paper2},{sim},{v3},{paper4},{live4},{adaptive},{live41},{v2_dollars},{v2_max_exposure},{v2_max_positions},{portfolio_enabled})
        ON CONFLICT(owner_id) DO UPDATE SET v41_live_enabled_at=CASE WHEN NOT {update41} THEN s.v41_live_enabled_at
            WHEN excluded.v41_live_enabled_at IS NULL THEN NULL ELSE coalesce(s.v41_live_enabled_at,excluded.v41_live_enabled_at) END,
        portfolio_risk_enabled=CASE WHEN {update_portfolio_mode} THEN excluded.portfolio_risk_enabled ELSE s.portfolio_risk_enabled END,
        v2_dollars=CASE WHEN {update_risk} THEN excluded.v2_dollars ELSE s.v2_dollars END,
        v2_max_exposure=CASE WHEN {update_risk} THEN excluded.v2_max_exposure ELSE s.v2_max_exposure END,
        v2_max_positions=CASE WHEN {update_risk} THEN excluded.v2_max_positions ELSE s.v2_max_positions END,
        v41_sim=CASE WHEN {'TRUE' if fields.get('v41_form')==['1'] else 'FALSE'} THEN excluded.v41_sim ELSE s.v41_sim END,sizing_mode=excluded.sizing_mode,shares=excluded.shares,
        dollars=excluded.dollars,symbols=excluded.symbols,sectors=excluded.sectors,versions=excluded.versions,
        enabled_at=CASE WHEN excluded.enabled_at IS NULL THEN NULL ELSE coalesce(s.enabled_at,excluded.enabled_at) END,
        v4_sim_enabled_at=CASE WHEN excluded.v4_sim_enabled_at IS NULL THEN NULL ELSE coalesce(s.v4_sim_enabled_at,excluded.v4_sim_enabled_at) END,
        v4_live_enabled_at=CASE WHEN excluded.v4_live_enabled_at IS NULL THEN NULL ELSE coalesce(s.v4_live_enabled_at,excluded.v4_live_enabled_at) END,
        v1_sim_at=CASE WHEN NOT {update12} THEN s.v1_sim_at WHEN excluded.v1_sim_at IS NULL THEN NULL ELSE coalesce(s.v1_sim_at,excluded.v1_sim_at) END,
        v2_sim_at=CASE WHEN NOT {update12} THEN s.v2_sim_at WHEN excluded.v2_sim_at IS NULL THEN NULL ELSE coalesce(s.v2_sim_at,excluded.v2_sim_at) END,
        v3_sim_enabled_at=CASE WHEN excluded.v3_sim_enabled_at IS NULL THEN NULL ELSE coalesce(s.v3_sim_enabled_at,excluded.v3_sim_enabled_at) END,
        v3_live_enabled_at=CASE WHEN excluded.v3_live_enabled_at IS NULL THEN NULL ELSE coalesce(s.v3_live_enabled_at,excluded.v3_live_enabled_at) END;""")

SECTOR_SCRIPT = """const boxes=[...form.querySelectorAll('[name=sector]')], master=form.querySelector('[data-all]');
 function sync(){const n=boxes.filter(b=>b.checked).length;master.checked=n>0&&n===boxes.length;master.indeterminate=n>0&&n<boxes.length}
 form.addEventListener('input',e=>{if(e.target===master)boxes.forEach(b=>b.checked=master.checked);sync()});sync();"""

def live_summary(owner):
    data=sql(f"""SELECT json_agg(t) FROM (SELECT symbol,quantity,broker_snapshot->>'status' AS status
        FROM rankfolio.routing_intent WHERE owner_id='{owner}' AND signal_id LIKE 'v41/%'
        AND terminal_at IS NULL ORDER BY id DESC) t;""")
    return ''.join('<p>'+html.escape(f"V4.1 · {x['symbol']} × {x['quantity']} · {x['status'] or 'Pending verification'}")+'</p>' for x in json.loads(data or '[]'))

def adaptive_summary(owner):
    state=json.loads(sql(f"SELECT state FROM rankfolio.adaptive_book WHERE owner_id='{owner}';") or '{}')
    if not state:return '<p>V4.1 · No paper scan recorded yet.</p>'
    def stamp(k):
        return time.strftime('%b %d %H:%M UTC',time.gmtime(state[k])) if state.get(k) else 'Pending'
    opened=state.get('positions',{})
    closed=state.get('closed',0)
    rate=f"{100*state.get('wins',0)/closed:.1f}%" if closed else '—'
    out=[f"<p>V4.1 paper · Last scan {stamp('scan')} · Last check {stamp('checked')}<br>",
         html.escape(state.get('status','Pending')),
         f"<br>{len(opened)} open · {closed} closed · Win rate {rate} · Realized net ${state.get('realized',0):,.2f}</p>"]
    for s,p in opened.items():
        out.append(html.escape(f"{s} × {p['qty']} · Entry {p['entry']:.2f} · Bid {p['mark']:.2f} · Stop {p['stop']:.2f} · Target {p['target']:.2f}")+'<br>')
    out.append('<details><summary>V4.1 checks and recent simulated exits</summary>')
    for x in state.get('watch',[]):out.append(html.escape(x['symbol']+' · '+x['reason'])+'<br>')
    for x in state.get('recent',[]):out.append(html.escape(f"{x['symbol']} · {x['reason']} · ${x['net']:.2f}")+'<br>')
    return ''.join(out)+'</details>'

def page(handler, status, body, session_cookie=None, *, referrer_policy="no-referrer"):
    nonce=secrets.token_urlsafe(18)
    body=body.replace("<!--controls-->", '<script nonce="'+nonce+'">const form=document.querySelector("form");'+SECTOR_SCRIPT+'</script>')
    document = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
         '<title>RankFolio trading settings</title><style>body{font:17px system-ui;max-width:38rem;margin:auto;padding:1.4rem;color:#17252b}label{display:block;margin:.6rem 0}input,select,button{font:inherit}button{padding:.55rem 1rem}</style>'
         '<h1>RankFolio trading settings</h1>'+body+'<p><a href="https://rankfolio.onrender.com">Return to RankFolio</a></p></html>').encode()
    handler.send_response(status)
    if session_cookie:
        handler.send_header("Set-Cookie",session_cookie)
    for key,value in [('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),
                      ('Content-Security-Policy',f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"),
                      ('Referrer-Policy',referrer_policy),('Content-Length',str(len(document)))]:
        handler.send_header(key,value)
    handler.end_headers()
    handler.wfile.write(document)

def dashboard(handler):
    try:
        session = identity(handler)
    except (OSError,subprocess.SubprocessError):
        return page(handler,503,'Phone session storage is temporarily unavailable. Please retry.')
    if not session:
        return page(handler,401,'<p>Connect your Schwab account to load its saved settings.</p><a href="/api/schwab/connect">Connect to Schwab</a>')
    owner, header, key = session
    csrf = digest('settings-form', owner + ':' + key)
    csrf_input = f'<input type="hidden" name="csrf" value="{csrf}">'
    saved = ''
    try:
        if handler.command=='POST':
            length=int(handler.headers.get('Content-Length','0'))
            if not 0<length<=8192:
                return page(handler,400,'Invalid form size.')
            fields=parse_qs(handler.rfile.read(length).decode(),max_num_fields=50)
            if not hmac.compare_digest(fields.get('csrf', [''])[0].encode(), csrf.encode()):
                return page(handler,403,'Reload trading settings and try saving again.',header)
            if fields.get('action') == ['forget']:
                sql(f"DELETE FROM rankfolio.remembered_device WHERE token_hash='{key}';")
                return page(handler,200,'This phone was signed out. Your account preferences remain saved.',device_cookie('',0))
            if fields.get('action') == ['market-data-check']:
                from schwab_market_check import run

                checks = ''.join(f'<dt><strong>{html.escape(label)}</strong></dt><dd>{html.escape(message)}</dd>'
                                 for label,message in run(owner))
                return page(handler,200,f'<h2>Schwab market data check</h2><dl>{checks}</dl>'
                            f'<p><a href="{PATH}">Back to trading settings</a></p>',header)
            save(owner,fields)
            saved='<p role="status">Trading settings saved on the server.</p>'
        p=settings(owner)
        from connection_manager import status as connection_status, settings_markup as connection_markup
        try:manager=connection_status(owner,key)
        except (OSError,ValueError,subprocess.SubprocessError):manager={}
        risk = json.loads(sql(f"SELECT row_to_json(v) FROM rankfolio.portfolio_risk_usage v WHERE owner_id='{owner}';") or '{}')
        connection = json.loads(sql(f"""SELECT json_build_object('reconnect',reconnect_required,
            'verified',coalesce(last_account_read >= now()-interval '6 minutes',false))
            FROM rankfolio.broker_connection WHERE owner_id='{owner}';""") or '{}')
    except (ValueError,KeyError,InvalidOperation):
        return page(handler,400,'Check portfolio risk limits, order size, symbols, sectors and any required V3, V4 or V4.1 live acknowledgements, then try again.')
    except (OSError,subprocess.SubprocessError):
        return page(handler,503,'RankFolio could not access the saved settings. Please retry.')
    used=risk.get('committed',0)
    missing=risk.get('unverified',0)
    slots=risk.get('slots',0)
    risk_note=(' · Limits not enforced in standard sizing mode' if not p['portfolio_risk_enabled'] else
        ' · New entries paused until unverified existing buys reconcile' if missing else
        ' · At or above configured limit; new entries blocked' if used>=p['v2_max_exposure'] or slots>=p['v2_max_positions'] else '')
    options=''.join(f'<option value="{v}" {"selected" if p["mode"]==v else ""}>{label}</option>' for v,label in [('shares','Whole shares'),('dollars','Investment dollars')])
    checks=''.join(f'<label><input type="checkbox" name="sector" value="{s}" {"checked" if s in p["sectors"] else ""}> {s}</label>' for s in SECTORS)
    if connection.get('reconnect'):
        status, color = 'Reconnect required', '#aa2020'
    elif not p['live']:
        status, color = 'Live trading disabled', '#555'
    elif connection.get('verified'):
        status, color = 'Schwab account verified · Live trading enabled', '#176d3e'
    else:
        status, color = 'Waiting for a successful Schwab account read', '#795400'
    v3_status = 'Off'
    if p.get('v3_live'):
        if not p['live']: v3_status = 'Selected · master live switch off'
        elif connection.get('reconnect'): v3_status = 'Reconnect required'
        elif not p['symbols'] and not p['sectors']: v3_status = 'No eligible symbols or sectors'
        elif not connection.get('verified'): v3_status = 'Waiting for Schwab account verification'
        else:
            try:
                active = sql(f"""SELECT 1 FROM rankfolio.v3_worker_status
                    WHERE owner_id='{owner}' AND checked>0 AND scanned_at>now()-interval '3 minutes';""")
                v3_status = 'Enabled · recent verified scan; awaiting qualifying entry' if active else 'Enabled · awaiting fresh verified scan'
            except (OSError,subprocess.SubprocessError):
                v3_status = 'Scanner status unavailable'
    return page(handler,200,saved+connection_markup(manager)+f"""<p><strong style="color:{color}">{status}</strong></p>
        <form method="post">{csrf_input}<fieldset><legend>Standard order sizing (when portfolio manager is off)</legend><label>Size each live order by <select name="mode">{options}</select></label>
        <label>Whole shares <input name="shares" type="number" min="1" required value="{p['shares'] or 1}"></label>
        <label>Investment dollars <input name="dollars" type="number" step=".01" min=".01" required value="{p['dollars'] or 10000}"></label></fieldset>
        <fieldset id="v2-risk"><legend>Portfolio risk manager · all live strategies</legend>
        <input type="hidden" name="portfolio_risk_form" value="1">
        <label><input type="checkbox" name="portfolio_risk_enabled" {'checked' if p['portfolio_risk_enabled'] else ''}> Use portfolio risk manager for V1, V2, V3, V4 and V4.1</label>
        <p><strong>{'Portfolio sizing active' if p['portfolio_risk_enabled'] else 'Standard sizing active'}</strong> · Uncheck to use saved whole-share or investment-dollar sizing instead. In standard mode the portfolio caps and cash-only checks are not enforced.</p>
        <input type="hidden" name="v2_risk_form" value="1">
        <label>Investment per trade ($) <input name="v2_dollars" type="number" min=".01" step=".01" required value="{p['v2_dollars']}"></label>
        <label>Maximum combined capital exposure ($) <input name="v2_max_exposure" type="number" min=".01" step=".01" required value="{p['v2_max_exposure']}"></label>
        <label>Maximum combined positions / pending buys <input name="v2_max_positions" type="number" min="1" max="100" required value="{p['v2_max_positions']}"></label>
        <p role="status"><strong>Committed capital:</strong> ${used:,.2f} / ${p['v2_max_exposure']:,.2f} · {slots}/{p['v2_max_positions']} slots · {missing} unverified{risk_note}</p>
        <p>When enabled, all strategies use cash-only, price-capped buys and share one capital and position limit. Existing RankFolio positions and unresolved buy reservations count until verified closed; unrelated manual holdings are not included. Capital is committed entry cost, not market value. Changing mode or reducing limits never cancels existing orders or changes exits. $300 daily profit is an objective, not an order trigger.</p></fieldset>
        <label>Stock symbols <input name="symbols" value="{html.escape(', '.join(p['symbols']),quote=True)}"></label>
        <fieldset><legend>Eligible sectors</legend><label><input type="checkbox" data-all> Select all sectors</label>{checks}</fieldset><p>A confirmed entry must match a selected symbol or sector.</p>
        <p><strong>Same-day re-entry block</strong> · After a sell fill, all live strategies skip that stock until a new signal on a later Eastern trading day. Paper trades follow a separate shared block.</p>
        <fieldset><legend>Entry strategy · Live Schwab trading</legend><label><input type="checkbox" name="version" value="V1" {'checked' if 'V1' in p['versions'] else ''}> V1 (5-mo ROI: N/A) · Previous</label> <label><input type="checkbox" name="version" value="V2" {'checked' if 'V2' in p['versions'] else ''}> V2 (5-mo ROI: N/A) · Current</label>
        <label><input type="checkbox" name="v3_live" {'checked' if p.get('v3_live') else ''}> V3 (5-mo ROI: N/A) · Advanced</label>
        <label><input type="checkbox" name="v4_live" {'checked' if p.get('v4_live') else ''} aria-describedby="v4_note"> V4 (5-mo ROI: N/A) · AI Precision</label>
        <input type="hidden" name="v41_controls" value="1">
        <label><input type="checkbox" name="v41_live" {'checked' if p.get('v41_live') else ''}> V4.1 · Adaptive</label></fieldset>
        <p>V4.1 live selection · {'On' if p.get('v41_live') else 'Off'}. Requires the master switch and a current shortlist. At most one new limit buy per 15-minute window, once per symbol per day. Uses your saved size and filters.</p>
        <p>Linked profit limit and trailing stop requested with entry. RankFolio attempts a market exit five minutes before close after confirming cancellations. Partial fills or failed protection may trigger an earlier market exit. Switching off stops new entries only. Existing exits continue. Check Schwab for rejected orders and overnight positions.</p>
        <label><input type="checkbox" name="v41_ack"> I authorize V4.1 real-money orders and ongoing exits. I understand stops and same-day exits are not guaranteed. Required when enabling.</label>
        {live_summary(owner)}
        <details><summary>How entries qualify and reach Schwab</summary>
        <p>Five-month ROI is unavailable. The public signal archive begins in December 2026, and there is no verified five-month series of attributed fills for these rules. N/A does not mean a zero return.</p>
        <p><b>V1</b> A 15-minute close breaks above the prior 20 bars’ highs. A close below the breakout level invalidates it. Weekly, daily and hourly grades must each reach 75, with a fresh 15-minute reading.</p>
        <p><b>V2</b> Uses the same breakout. Hourly and daily grades must each reach 75. At least four rounded grades across 15m, 30m, 1h, daily, weekly and monthly must reach 70. A current 15m reading is required.</p>
        <p><b>V3</b> A new crossing to 75 uses technical grades (40%), relative volume (20%), benchmark direction (15%), volatility and resistance room (15%) and Schwab spread (10%). All six frames and a fresh real-time quote are required. Live opt-in is separate from simulation.</p>
        <p><b>V4</b> Uses Schwab quotes and daily history to verify pooled replay candidates using logistic regression and gradient boosting. Requires a score of 65% or more, known overhead room of at least 1.5% and daily ATR above zero and at most 4%. Model scores are uncalibrated.</p>
        <p>V1–V3 target 1% net after estimated costs when the entry is within 1% below the prior 52-week high or higher. Other entries follow the daily target rules.</p>
        <p>V1–V4 require an enabled account and strategy, matching symbol or sector, regular hours, fresh data, available funds and no existing position or active order for the symbol. When the portfolio manager is enabled, all strategies use price-capped buys. Standard sizing may submit market buys (V4.1 retains its bracket-limit order). After fill verification the worker attempts a good-till-canceled profit limit sell. A reservation or submission does not guarantee a fill or exit. There is no automatic protective stop in this path.</p></details>
        <p id="v4_note"><strong>V4 live selection: {'On' if p.get('v4_live') else 'Off'}</strong> · Master live trading must also be on. V4 uses the same size and filters. Disabling entries does not cancel orders.</p>
        <label><input type="checkbox" name="v4_ack"> I understand V4 can submit real-money market buys. Its historical results are preliminary. No automatic stop-loss or time exit. Required on first activation.</label>
        <p>The first eligible signal can open a trade. Simultaneous signals use V1, then V2, V3 and V4.</p>
        <p><strong>V3 live status: {v3_status}</strong></p>
        <label><input type="checkbox" name="v3_ack"> I understand V3 live trading can place real-money equity orders when the master live switch is on. Required when first enabling.</label>
        <p>V3 uses the existing order size and filters. Turning V3 live off stops new V3 entries; existing orders and positions are not canceled.</p>
        <fieldset id="paper"><legend>Paper trading</legend>
        <input type="hidden" name="paper12_form" value="1">
        <label><input type="checkbox" name="v1_sim" {'checked' if p.get('v1_sim') else ''}> V1 · Previous — simulated trading</label>
        <label><input type="checkbox" name="v2_sim" {'checked' if p.get('v2_sim') else ''}> V2 · Current — simulated trading</label>
        <p>V1 and V2 simulate new matching signals separately using Schwab five-minute bars and $10,000 per modeled trade. Unchecking stops new paper entries only. Live orders are controlled separately above.</p>
        <label><input type="checkbox" name="v3_sim" {'checked' if p.get('v3_sim') else ''}> Enable V3 research and simulated trading</label>
        <label><input type="checkbox" name="v4_sim" {'checked' if p.get('v4_sim') else ''}> Enable V4 Schwab paper scorecard</label>
        <input type="hidden" name="v41_form" value="1">
        <label><input type="checkbox" name="v41_sim" {'checked' if p.get('v41_sim') else ''}> Enable V4.1 · Schwab paper scanner</label>
        <p>Every 15 minutes during the regular session. Uses saved order size and filters. No real orders. Turning this off stops new simulated entries. Open positions continue to be monitored.</p>
        {adaptive_summary(owner)}
        <p>Yahoo-based AI candidates require Schwab price confirmation. Private paper trades use Schwab bars with target-only exits. The public research replay is separate.</p>
        <p><a href="/api/schwab/live-data">Compare V1, V2 and V3 simulations</a></p>
        <p><a href="https://rankfolio.onrender.com/v4.html">V4 public research and backtests</a></p></fieldset>
        <label><input type="checkbox" name="live" {'checked' if p['live'] else ''}> Request live trading</label>
        <button>Save trading settings</button></form>
        <p>Your settings stay saved until you edit them. <a href="/api/schwab/connect">Renew Schwab authorization</a></p>
        <h2>Schwab market data</h2>
        <p><a href="/api/schwab/progressive-settings">Progressive scoring · authorize scanner market data</a></p>
        <p><a href="/api/schwab/card-connect">Use Schwab prices on RankFolio stock cards</a></p>
        <p><a href="/api/schwab/live-data">Open live Schwab quotes and modeled trades</a></p>
        <p>Check quote coverage, minute bars, positions and recent orders. This check does not place orders.</p>
        <form method="post">{csrf_input}<button name="action" value="market-data-check">Check Schwab market data</button></form>
        <form method="post">{csrf_input}<button name="action" value="forget">Forget this device</button></form><!--controls-->""",header)



