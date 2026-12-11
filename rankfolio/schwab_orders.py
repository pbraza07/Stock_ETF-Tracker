"""Single-leg Schwab equity orders. Persist intent before calling submit()."""
import json
import re
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = 'https://api.schwabapi.com/trader/v1/accounts'


class ReconciliationRequired(RuntimeError):
    """The broker may already have accepted this submission."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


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


class EquityOrders:
    def __init__(self, account_hash, access_token, transport=None):
        if not re.fullmatch(r'[A-Za-z0-9_-]+', account_hash) or not access_token:
            raise ValueError('Missing linked account or authorization')
        self.url = f'{API}/{account_hash}/orders'
        self.headers = {'Authorization': 'Bearer ' + access_token, 'Content-Type': 'application/json'}
        self.open = transport or build_opener(NoRedirect()).open

    def submit(self, symbol, side, shares, price):
        body = json.dumps(limit_order(symbol, side, shares, price)).encode()
        request = Request(self.url, data=body, headers=self.headers, method='POST')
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
