"""Fund classifications and portfolio weights from published fund snapshots."""

import csv
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from dividends import fetch, parse_date

ROOT = Path(__file__).resolve().parent
SEED = ROOT / 'funds.json'
STRING = r'"(?:[^"\\]|\\.)*"'
NUMBER = r'-?(?:\d+(?:\.\d+)?|\.\d+)'


def text_field(page, name):
    match = re.search(r'\b' + name + ':(' + STRING + ')', page)
    return json.loads(match[1]) if match else None


def lookup(symbol):
    url = 'https://stockanalysis.com/etf/' + quote(symbol.lower(), safe='') + '/holdings/'
    page = fetch(url)
    scope = re.search(r'holdingsOf:(' + STRING + r').*?\bdata:\[(.*?)\]', page, re.S)
    if not scope or json.loads(scope[1]) != symbol:
        return {}
    holdings = [[json.loads(ticker).lstrip('$'), json.loads(name), float(weight)] for ticker, name, weight in
                re.findall(r'\{no:\d+,s:(' + STRING + r'),n:(' + STRING + r'),holdingWeight:(' + NUMBER + r')(?=[,}])', scope[2])]
    if not holdings:
        return {}
    sectors = [[json.loads(name), float(weight)] for name, weight in
               re.findall(r'\{n:(' + STRING + r'),w:(' + NUMBER + r')\}', page.split('sectors:[', 1)[-1].split(']', 1)[0])
               ] if 'sectors:[' in page else []
    latest = parse_date(text_field(page, 'lastUpdated'), '%b %d, %Y')
    aum = re.search(r'\baum:(' + NUMBER + r')(?=[,}])', page)
    count = re.search(r'\btotalHoldings:(\d+)', page)
    return dict(category=text_field(page, 'category'), assetClass=text_field(page, 'assetClass'),
                date=latest.isoformat() if latest else None, holdings=holdings, sectors=sectors,
                assets=float(aum[1]) if aum else None, count=int(count[1]) if count else None)


def fund_data(symbols, refresh=False):
    previous = json.loads(SEED.read_text()) if SEED.exists() else {}
    def load(symbol):
        old = previous.get(symbol, {})
        if not refresh and old.get('holdings'):
            return old
        try:
            latest = lookup(symbol)
        except (OSError, ValueError, TypeError):
            return old
        if latest.get('holdings') and (latest.get('date') or '') >= (old.get('date') or ''):
            return {**old, **{k: v for k, v in latest.items() if v}}
        return old

    tickers = sorted(set(symbols))
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(tickers, pool.map(load, tickers)))


if __name__ == '__main__':
    with (ROOT.parent / 'data/market_snapshot.csv').open() as file:
        funds = fund_data((row['Symbol'] for row in csv.DictReader(file) if row['Type'] == 'ETF'), refresh=True)
    SEED.write_text(json.dumps(funds, sort_keys=True, separators=(',', ':')) + '\n')
    print('ETF holdings:', sum(bool(fund.get('holdings')) for fund in funds.values()), '/', len(funds))
