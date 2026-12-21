"""Owner-only read-only Schwab checks. Keep quotes, bars and orders out of public feeds."""
import json
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request
from zoneinfo import ZoneInfo

BASE = 'https://api.schwabapi.com'
EASTERN = ZoneInfo('America/New_York')


class AuthorizationUnavailable(ValueError):
    pass


def market_time(stamp):
    return datetime.fromtimestamp(stamp / 1000, EASTERN).strftime('%Y-%m-%d %I:%M %p %Z')


def authorized_grant(owner):
    from broker_settings import sql
    from order_worker import unpack

    row = sql(f"""SELECT json_build_object('token',encode(encrypted_credentials,'hex'),
        'account',encode(encrypted_account_hash,'hex'),'reconnect',reconnect_required)
        FROM rankfolio.broker_connection WHERE owner_id='{owner}';""")
    connection = json.loads(row) if row else {}
    if not connection or connection['reconnect']:
        raise AuthorizationUnavailable('Renew Schwab authorization in Trading settings.')
    token = unpack(connection['token'])
    if time.time() + 90 >= token['received_at'] + int(token['expires_in']):
        raise AuthorizationUnavailable('The saved access token is expiring. Renew Schwab authorization in Trading settings.')
    return unpack(connection['account']), token['access_token']


def tracked_symbols(read):
    catalog = read(Request('https://rankfolio.onrender.com/market.json'))
    symbols = sorted(set(catalog['stocks']) | {'SPY', 'QQQ'})
    aliases = {symbol.replace('-', '/'): symbol for symbol in symbols
               if re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,14}', symbol)}
    if not aliases:
        raise ValueError('Stock universe is unavailable')
    return aliases


def quote_coverage(get, symbols):
    quotes = {}
    for start in range(0, len(symbols), 50):
        payload = get('/marketdata/v1/quotes', {'symbols': ','.join(symbols[start:start+50]), 'fields': 'quote'})
        quotes.update({symbol: entry for symbol, entry in payload.items() if isinstance(entry, dict)})
    records = [quotes.get(symbol, {}) for symbol in symbols]
    realtime = [entry for entry in records if entry.get('realtime') is True]
    fresh = 0
    for entry in realtime:
        stamp = (entry.get('quote') or {}).get('quoteTime')
        if type(stamp) in (int, float) and -5 <= time.time() - stamp / 1000 <= 120:
            fresh += 1
    unavailable = sum(not isinstance(entry.get('quote'), dict) for entry in records)
    return f'{len(realtime)} of {len(symbols)} symbols reported real-time entitlement. {fresh} had a quote timestamp within two minutes. {unavailable} had no quote. Includes SPY and QQQ.'


def minute_history(get):
    now = int(time.time() * 1000)
    start = now - 4 * 86400 * 1000
    samples = []
    for symbol in ('SPY', 'DHR', 'SHOP'):
        data = get('/marketdata/v1/pricehistory', {'symbol': symbol, 'periodType': 'day',
                   'startDate': start, 'endDate': now, 'frequencyType': 'minute',
                   'frequency': 1, 'needExtendedHoursData': 'false'})
        bars = data.get('candles') or []
        stamps = [bar['datetime'] for bar in bars if type(bar.get('datetime')) is int
                  and start <= bar['datetime'] and bar['datetime'] + 60_000 <= now]
        if stamps:
            latest = max(stamps)
            freshness = ('within three minutes' if now - latest <= 180_000
                         else 'older than three minutes')
            samples.append(f'{symbol} latest completed minute {market_time(latest)} ({freshness})')
        else:
            samples.append(f'{symbol} has no completed bars')
    return '. '.join(samples) + '.'


def stream_check(get, access_token):
    preferences = get('/trader/v1/userPreference')
    streams = preferences.get('streamerInfo') or []
    if not streams:
        return 'Schwab returned no streaming configuration.'
    script = Path(__file__).with_name('schwab_stream_check.js')
    process = subprocess.run(['node', str(script)], input=json.dumps({
        'stream': streams[0], 'accessToken': access_token,
    }), capture_output=True, text=True, check=False, timeout=14)
    if process.returncode:
        return 'The streaming probe could not start on this host.'
    outcome = json.loads(process.stdout)
    if outcome.get('error') == 'runtime':
        return 'The host needs a Node runtime with WebSocket support.'
    if outcome.get('login') is not True:
        return 'Schwab stream login could not be confirmed.'
    now = int(time.time() * 1000)
    def describe(field, label):
        stamp = outcome.get(field)
        if type(stamp) is not int or not 0 < stamp <= now + 5_000:
            return f'{label} timestamp unavailable'
        age = 'within three minutes' if now - stamp <= 180_000 else 'older than three minutes'
        return f'{label} {market_time(stamp)} ({age})'
    return ('Stream login succeeded. SPY ' + describe('quoteAt', 'quote') + '. SPY ' +
            describe('barAt', 'minute bar') + '.')


def account_details(get, account_hash, token, read):
    from schwab_orders import read_linked_account
    _, account = read_linked_account(token, account_hash=account_hash, read=read)
    cutoff = datetime.now(timezone.utc)
    def format_time(value):
        return value.isoformat(timespec='seconds').replace('+00:00', 'Z')
    query = {'fromEnteredTime': format_time(cutoff - timedelta(days=7)),
             'toEnteredTime': format_time(cutoff), 'maxResults': 100}
    path = '/trader/v1/accounts/' + quote(account_hash, safe='') + '/orders'
    orders = get(path, query)
    if not isinstance(orders, list):
        raise ValueError('Unexpected order response')
    return account, orders


def account_snapshot(get, account_hash, token, read):
    account, orders = account_details(get, account_hash, token, read)
    return f"Linked account verified. {len(account.get('positions') or [])} positions and {len(orders)} recent orders read from Schwab, up to 100 orders over seven days."


def run(owner):
    from order_worker import read

    try:
        account_hash, token = authorized_grant(owner)
    except AuthorizationUnavailable as error:
        return [('Authorization', str(error))]
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        return [('Authorization', 'The saved connection could not be read.')]

    def get(path, query=None):
        return read(Request(BASE + path + ('?' + urlencode(query) if query else ''),
                            headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}))

    checks = (
        ('Account and recent orders', lambda: account_snapshot(get, account_hash, token, read)),
        ('Quote coverage', lambda: quote_coverage(get, list(tracked_symbols(read)))),
        ('Minute history', lambda: minute_history(get)),
        ('Streaming sample', lambda: stream_check(get, token)),
    )
    outcomes = []
    for label, check in checks:
        try:
            message = check()
        except HTTPError as error:
            reason = ' Check app access and account entitlements.' if error.code in (401, 403) else ''
            message = f'The request returned HTTP {error.code}.{reason}'
            error.close()
        except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError):
            message = 'This check did not complete. Try again during a regular market session.'
        outcomes.append((label, message))
    return outcomes
