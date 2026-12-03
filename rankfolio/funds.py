"""Fund classifications and portfolio weights from published fund snapshots."""

import csv
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from dividends import fetch, parse_date

ROOT = Path(__file__).resolve().parent
SEED = ROOT / 'funds.json'
YAHOO_SEED = ROOT / 'funds_yahoo.json'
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


def yahoo_percent(value):
    match = re.fullmatch(r'(' + NUMBER + r')%', value.replace(',', '').replace('−', '-').strip())
    return float(match[1]) if match else None


def yahoo_assets(value):
    match = re.fullmatch(r'\$?(' + NUMBER + r')([KMBT]?)', value.replace(',', '').strip(), re.I)
    if match:
        return float(match[1]) * {'': 1, 'K': 1e3, 'M': 1e6, 'B': 1e9, 'T': 1e12}[match[2].upper()]
    return None


def yahoo_profile(page, symbol, section):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(page, 'html.parser')
    canonical = soup.find('link', rel='canonical')
    path = unquote(urlsplit(canonical.get('href', '')).path).strip('/').split('/') if canonical else []
    if path != ['quote', symbol, section]:
        return {}
    fields = {}
    for row in soup.select('section[data-testid="overview"] tr'):
        cells = row.find_all(['th', 'td'])
        if len(cells) == 2:
            fields[cells[0].get_text(' ', strip=True)] = cells[1].get_text(' ', strip=True)
    sector_weights = []
    for row in soup.select('section[data-testid="etf-sector-weightings-overview"] .content'):
        label, value = row.find('a'), row.select_one('.data')
        weight = yahoo_percent(value.get_text(' ', strip=True)) if value else None
        if label and weight is not None and weight > 0:
            sector_weights.append([label.get_text(' ', strip=True), weight])

    positions = []
    for row in soup.select('section[data-testid="top-holdings"] .content'):
        for weight_cell in row.select(':scope > .data'):
            company = weight_cell.find_previous_sibling()
            ticker_box = company.find_previous_sibling() if company else None
            anchor = ticker_box.select_one('[data-testid="ticker-container"]') if ticker_box else None
            ticker = (anchor.get('aria-label') or anchor.get_text(' ', strip=True)) if anchor else ''
            company_name = company.get_text(' ', strip=True) if company else ''
            weight = yahoo_percent(weight_cell.get_text(' ', strip=True))
            if weight is not None and (ticker or company_name):
                positions.append([ticker, company_name or ticker, weight])
    profile = dict(category=fields.get('Category'), family=fields.get('Fund Family'),
                   assets=yahoo_assets(fields.get('Net Assets', '')), dividendYield=yahoo_percent(fields.get('Yield', '')),
                   holdings=positions, sectors=sector_weights)
    return {key: value for key, value in profile.items() if value is not None and value not in ('', '--', '—', [], 'N/A')}


def yahoo_lookup(symbol, section):
    url = 'https://finance.yahoo.com/quote/' + quote(symbol, safe='') + '/' + section + '/'
    return yahoo_profile(fetch(url), symbol, section)


def fund_data(symbols, refresh=False):
    previous = json.loads(SEED.read_text()) if SEED.exists() else {}
    primary = json.loads(YAHOO_SEED.read_text()) if YAHOO_SEED.exists() else {}
    def load(symbol):
        old = previous.get(symbol, {})
        result = dict(old)
        if symbol in primary:
            result['yahoo'] = primary[symbol]
        if not refresh and (old.get('holdings') or result.get('yahoo', {}).get('holdings')):
            return result
        if refresh:
            latest_yahoo = {}
            for section in ('holdings', 'profile'):
                try:
                    latest_yahoo.update(yahoo_lookup(symbol, section))
                except (OSError, ValueError, TypeError):
                    pass
                if all(field in latest_yahoo for field in ('category', 'family', 'assets', 'dividendYield')):
                    break
            if latest_yahoo:
                result['yahoo'] = {**primary.get(symbol, {}), **latest_yahoo}
        try:
            latest = lookup(symbol)
            if latest.get('holdings') and (latest.get('date') or '') >= (old.get('date') or ''):
                result.update({key: value for key, value in latest.items() if value})
        except (OSError, ValueError, TypeError):
            pass
        return result

    tickers = sorted(set(symbols))
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(tickers, pool.map(load, tickers)))


if __name__ == '__main__':
    with (ROOT.parent / 'data/market_snapshot.csv').open() as file:
        funds = fund_data((row['Symbol'] for row in csv.DictReader(file) if row['Type'] == 'ETF'), refresh=True)
    yahoo = {symbol: info.pop('yahoo') for symbol, info in funds.items() if info.get('yahoo')}
    for target, records in ((SEED, funds), (YAHOO_SEED, yahoo)):
        target.write_text(json.dumps(records, sort_keys=True, separators=(',', ':')) + '\n')
    print('ETF holdings:', sum(bool(fund.get('holdings')) for fund in funds.values()), '/', len(funds))
    print('Yahoo ETF profiles:', len(yahoo), '/', len(funds))
