"""Single-leg Schwab equity orders. Persist intent before calling submit()."""
import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = 'https://api.schwabapi.com/trader/v1/accounts'


class ReconciliationRequired(RuntimeError):
    """The broker may already have accepted this submission."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_linked_account(access_token, *, account_hash=None, read):
    """Use the same authenticated reads for linking and routing."""
    headers = {'Authorization': 'Bearer ' + access_token}
    links = read(Request(API+'/accountNumbers', headers=headers))
    matches = [link for link in links if account_hash is None or link['hashValue']==account_hash]
    if len(matches)!=1:
        raise ValueError('Select exactly one linked Schwab account')
    link = matches[0]
    accounts = read(Request(API+'?fields=positions', headers=headers))
    states = [item['securitiesAccount'] for item in accounts
              if str(item['securitiesAccount']['accountNumber'])==str(link['accountNumber'])]
    if len(states)!=1 or not isinstance(states[0].get('currentBalances'),dict):
        raise ValueError('Linked Schwab account balances unavailable')
    return link, states[0]


def account_http_detail(error):
    """Report the failed step and a safe category without logging request identifiers."""
    path = urlsplit(error.url).path
    if path == '/trader/v1/accounts/accountNumbers':
        endpoint = 'linked accounts'
    elif path == '/trader/v1/accounts':
        endpoint = 'account positions and balances'
    else:
        endpoint = 'order status'
    reason = 'no recognized error reason'
    try:
        body = error.read(8192).decode('utf-8','replace').casefold().replace('_',' ')
        for fragments, label in (
            (('invalid access token','invalid token','expired token','token expired'), 'access token rejected'),
            (('invalid account','account not found'), 'account rejected'),
            (('insufficient scope','unauthorized','not authorized','access denied'), 'permission rejected'),
            (('invalid request','invalid parameter','invalid query'), 'request rejected'),
        ):
            if any(fragment in body for fragment in fragments):
                reason = label
                break
    except (AttributeError,OSError):
        pass
    return f'Schwab {endpoint} HTTP {error.code} ({reason})'


def limit_order(symbol, side, shares, price):
    if not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,14}', symbol):
        raise ValueError('Invalid equity symbol')
    if side not in ('BUY', 'SELL') or type(shares) is not int or shares < 1:
        raise ValueError('Invalid side or share count')
    value = Decimal(str(price))
    if not value.is_finite() or value <= 0:
        raise ValueError('Invalid limit price')
    tick = Decimal('.01') if value >= 1 else Decimal('.0001')
    value = value.quantize(tick, rounding=ROUND_FLOOR if side == 'BUY' else ROUND_CEILING)
    if value <= 0:
        raise ValueError('Limit below minimum tick')
    return {
        'orderType': 'LIMIT', 'session': 'NORMAL', 'orderStrategyType': 'SINGLE',
        'price': format(value, 'f'), 'duration': 'DAY' if side == 'BUY' else 'GOOD_TILL_CANCEL',
        'orderLegCollection': [{'instruction': side, 'quantity': shares,
                                'instrument': {'assetType': 'EQUITY', 'symbol': symbol}}],
    }


def market_buy_order(symbol, shares):
    order = limit_order(symbol, 'BUY', shares, '1')
    del order['price']
    order['orderType'] = 'MARKET'
    return order


class EquityOrders:
    def __init__(self, account_hash, access_token, transport=None):
        if not re.fullmatch(r'[A-Za-z0-9_-]+', account_hash) or not access_token:
            raise ValueError('Missing linked account or authorization')
        self.account_hash = account_hash
        self.access_token = access_token
        self.url = f'{API}/{account_hash}/orders'
        self.headers = {'Authorization': 'Bearer ' + access_token}
        self.open = transport or build_opener(NoRedirect()).open

    def submit(self, symbol, side, shares, price):
        order = market_buy_order(symbol, shares) if side == 'BUY' and price is None else limit_order(symbol, side, shares, price)
        body = json.dumps(order).encode()
        request = Request(self.url, data=body, headers={**self.headers,'Content-Type':'application/json'}, method='POST')
        try:
            with self.open(request, timeout=15) as response:
                location = urlsplit(response.headers.get('Location', ''))
                prefix = urlsplit(self.url).path + '/'
                if response.status == 201 and location.path.startswith(prefix):
                    order_id = location.path[len(prefix):]
                    if re.fullmatch(r'[0-9]+', order_id):
                        return order_id
        except HTTPError as error:
            if error.code in (400, 401, 403, 404, 422):
                raise ValueError(f'Schwab rejected order (HTTP {error.code})') from None
            raise ReconciliationRequired('Check broker order history before resubmission') from None
        except (OSError, ValueError):
            pass
        raise ReconciliationRequired('Submission outcome unknown. Check broker order history.')

    def read(self, order_id):
        if not re.fullmatch(r'[0-9]+', str(order_id)):
            raise ValueError('Invalid broker order ID')
        request = Request(f'{self.url}/{order_id}', headers=self.headers)
        with self.open(request, timeout=15) as response:
            order = json.load(response)
        if str(order.get('orderId')) != str(order_id):
            raise ValueError('Broker order ID mismatch')
        return order

    def recovery_candidates(self, reservation, *, now):
        """Read matching orders. A match alone cannot prove who submitted it."""
        start = datetime.fromisoformat(reservation['reserved_at'])
        if start.tzinfo is None or now.tzinfo is None or start > now:
            raise ValueError('Invalid reservation time')
        end = min(now, start + timedelta(minutes=5))
        if end <= start:
            return []
        stamp = lambda value: value.astimezone(timezone.utc).isoformat(timespec='milliseconds')
        query = urlencode({'fromEnteredTime': stamp(start), 'toEnteredTime': stamp(end),
                           'maxResults': 3000})
        with self.open(Request(self.url + '?' + query, headers=self.headers), timeout=15) as response:
            orders = json.load(response)
        if not isinstance(orders, list) or len(orders) >= 3000:
            raise ReconciliationRequired('Broker order history may be incomplete')
        market = (reservation.get('exit_signal') or {}).get('buyOrderType') == 'MARKET'
        expected = (market_buy_order(reservation['symbol'], reservation['quantity']) if market else
                    limit_order(reservation['symbol'], reservation['side'],
                                reservation['quantity'], reservation['limit_price']))
        matches = []
        for order in orders:
            if (order.get('orderType') != expected['orderType'] or order.get('orderStrategyType') != 'SINGLE'
                    or order.get('session') != expected['session']
                    or order.get('duration') != expected['duration']
                    or (not market and order.get('price') is None)):
                continue
            legs = order.get('orderLegCollection', [])
            if len(legs) != 1:
                continue
            leg, = legs
            instrument = leg.get('instrument', {})
            if (instrument.get('assetType') == 'EQUITY'
                    and instrument.get('symbol') == reservation['symbol']
                    and leg.get('instruction') == reservation['side']
                    and leg.get('quantity') == reservation['quantity']
                    and (market or Decimal(str(order['price'])) == Decimal(expected['price']))):
                matches.append(order)
        return matches
