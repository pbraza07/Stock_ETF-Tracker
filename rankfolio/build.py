"""Publish only RankFolio public assets and MarketScope stock research fields."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import json
import math
import os
import shutil
import sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from current_stock_ranks import rank_snapshot
from company_calendar import calendar, ISSUER
from analyst_refresh import read_cache, overlay, stamp as analyst_stamp
from dividends import dividend_data
from funds import fund_data
from etf_catalog import public_catalog
from history import publish_history
from historical_drawdown import dated_drawdown
from top12_data import load_monthly
from price_history import publish as publish_prices

DATA = ROOT / 'data'
OUT = ROOT / 'rankfolio-dist'
OUT.mkdir(exist_ok=True)
shutil.copy(ROOT/'rankfolio/v4.html',OUT/'v4.html')
shutil.copy(DATA/'legacy-losses.json',OUT/'legacy-losses.json')
if (DATA/'v4-forward.json').exists():
    shutil.copy(DATA/'v4-forward.json',OUT/'v4-forward.json')
if (DATA/'v4.json').exists():
    shutil.copy(DATA/'v4.json',OUT/'v4.json')
for asset in ('index.html','style.css','i18n.js','language.js','app.js','market_tools.js','sector_performance.js','signal-sw.js','manifest.webmanifest','rankfolio-touch.png','rankfolio-192.png','rankfolio-512.png'):
    shutil.copy(Path(__file__).with_name(asset), OUT / asset)

def number(value):
    try:
        n = float(value)
        return round(n, 4) if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None

snapshot = pd.read_csv(DATA / 'market_snapshot.csv')
# Use the same completed calendar years and adjusted returns as MarketScope.
end_year = pd.to_datetime(snapshot['Data As Of'], utc=True, errors='coerce').max().year - 1

def annualized(row, years):
    returns = [number(row.get(str(year))) for year in range(end_year-years+1,end_year+1)]
    if any(r is None or r < -100 for r in returns):
        return None
    return round((math.prod(1+r/100 for r in returns)**(1/years)-1)*100, 2)

catalog = public_catalog(currency='USD')
usd_funds = {row[0] for row in catalog['rows']}
stocks, funds = {}, {}
for row in snapshot[snapshot.Type.isin(['Stock', 'ETF'])].fillna('').to_dict('records'):
    symbol = row['Symbol']
    if row['Type'] == 'ETF' and symbol not in usd_funds:
        continue
    instruments = funds if row['Type'] == 'ETF' else stocks
    individual = {year: number(row.get(str(year))) for year in range(end_year - 19, end_year + 1)}
    instruments[symbol] = dict(kind=row['Type'], annualReturns=individual, cagr=[annualized(row,n) for n in (1,5,10,20)],name=row['Name'], sector=row['Sector'], price=number(row['Price']),
                          targets={key.lower():number(row.get('Price Target '+key)) for key in ('Low','Average','High')},
                          targetDate=row.get('Price Target Updated ET') or '', targetSource=row.get('Price Target Source') or '',
                          rating=row.get('Analyst Rating') or 'Not Rated', ratingSource=row.get('Rating Source') or '',
                          ratingDate=row.get('Rating Updated ET') or '', change=number(row['1D']), date=row['Data As Of'], cap=number(row['MarketCap']),
                          returns=[number(row[key]) for key in ('1M','3M','6M','YTD')])
analyst_cache = read_cache()
for symbol, stock in stocks.items():
    overlay(stock, analyst_cache.get('records', {}).get(symbol, {}))
ranked, date, _ = rank_snapshot(snapshot, 'Sustained momentum')
leaders = []
for row in ranked.sort_values(['Sector rank','Score','Symbol'],ascending=[True,False,True]).to_dict('records'):
    leaders.append(dict(symbol=row['Symbol'], rank=int(row['Sector rank']), score=number(row['Score']),
                        sector=row['Sector'], driver=f"Momentum score {row['Score']:.1f}/100 across 1, 3 and 6 months."))
groups = [leaders]
dates = [str(date.date())]
scores = pd.read_csv(DATA / 'rankfolio_sector_scores.csv', dtype={'Maximum Drawdown Trough': 'string'}).set_index('Symbol')
years = sorted(c for c in snapshot if c.isdigit() and len(c) == 4)
stock_monthly = load_monthly(stocks, years, remote=False)
monthly = stock_monthly['returns']
for row in snapshot[snapshot.Type.eq('Stock')].to_dict('records'):
    symbol = row['Symbol']
    score = scores.loc[symbol] if symbol in scores.index else {}
    trough = score.get('Maximum Drawdown Trough')
    drawdown = number(score.get('Maximum Drawdown %'))
    if pd.notna(trough) and drawdown is not None:
        stocks[symbol]['drawdown'] = dict(value=drawdown, trough=str(trough))
        continue
    observations = pd.Series(monthly[symbol], dtype=float).sort_index()
    minimum_observations = 12
    if len(observations) < 24:
        annual = pd.to_numeric(pd.Series({year: row.get(year) for year in years}), errors='coerce') / 100
        annual = annual[annual.gt(-1)]
        if len(annual) >= 3:
            observations = annual
            minimum_observations = 3
    if len(observations) >= minimum_observations:
        value, trough = dated_drawdown(observations)
        stocks[symbol]['drawdown'] = dict(value=number(value), trough=trough)
for kind in ('Recession', 'Max Profit'):
    rows = []
    for symbol, stock in stocks.items():
        record = scores.loc[symbol] if symbol in scores.index else {}
        score = number(record.get(kind + ' Score'))
        rows.append(dict(symbol=symbol, sector=stock['sector'], score=score,
                         driver=f"{kind} model score {score:.1f}/100." if score is not None else "Insufficient data for a model score."))
    groups.append(rows)
    dates.append(str(scores['AsOf'].iloc[0]))
leader_symbols = {row['symbol'] for row in leaders}
leaders.extend(dict(symbol=s, sector=v['sector'], score=None, driver='Insufficient comparable momentum data.')
               for s, v in stocks.items() if s not in leader_symbols)
summaries = {}
for line in Path(__file__).with_name('business.txt').read_text().splitlines():
    symbols, description = line.split('|', 1)
    summaries.update(dict.fromkeys(symbols.split(), description))
from company_facts import supplement
cnn_facts = supplement(stocks)
earnings = calendar(stocks, cnn_facts)
dividends = dividend_data(stocks, funds=funds)
for symbol, instrument in {**stocks, **funds}.items():
    dividend = dividends[symbol]
    instrument['dividend'] = dividend
    trailing = 0 if dividend.get('status') == 'none' else dividend.get('trailingCash')
    price = instrument['price']
    instrument['dividendYield'] = number(100 * trailing / price) if trailing is not None and price and price > 0 else None

holdings_dir = OUT / 'funds'
holdings_dir.mkdir(exist_ok=True)
fund_profiles = fund_data(funds)
for symbol, info in fund_profiles.items():
    instrument = funds[symbol]
    instrument['name'] = instrument['sector']  # The ETF dataset stores its full fund name in Sector.
    primary = info.get('yahoo', {})
    instrument['sector'] = primary.get('category') or info.get('category') or 'Unclassified'
    instrument['assets'] = primary.get('assets', info.get('assets'))
    instrument['assetClass'] = info.get('assetClass')
    instrument['family'] = primary.get('family')
    if 'dividendYield' in primary:
        instrument['dividendYield'] = primary['dividendYield']
        instrument['yieldSource'] = 'Yahoo Finance'
    sectors = primary.get('sectors') or info.get('sectors', [])
    if sectors:
        instrument['topSector'] = max(sectors, key=lambda sector: sector[1])
    (holdings_dir / (symbol + '.json')).write_text(json.dumps(info, ensure_ascii=False, allow_nan=False, separators=(',', ':')))
fund_monthly = load_monthly(funds, years, remote=False)
fund_returns = fund_monthly['returns']
for symbol, fund in funds.items():
    observations = pd.Series(fund_returns[symbol], dtype=float).sort_index()
    if len(observations) >= 12:
        value, trough = dated_drawdown(observations)
        fund['drawdown'] = dict(value=number(value), trough=trough)
for symbol, stock in stocks.items():
    stock['cnn'] = cnn_facts.get(symbol, {})
    stock['business'] = summaries.get(symbol, '')
    stock['earnings'] = earnings.get(ISSUER.get(symbol, symbol), {})
meta = json.loads((DATA / 'snapshot_metadata.json').read_text())
sector_holdings = {}
for row in leaders:
    if not row['sector'] or row['symbol'] not in stocks or row['score'] is None:
        continue
    holdings = sector_holdings.setdefault(row['sector'], [])
    if len(holdings) < 5 and row['symbol'] not in holdings:
        holdings.append(row['symbol'])
sector_prices = publish_prices({**stocks, **funds}, OUT,
                              sector_symbols={symbol for holdings in sector_holdings.values() for symbol in holdings})
(OUT/'sector-performance.json').write_text(json.dumps(
    {'sectors': sector_holdings, 'prices': sector_prices}, allow_nan=False, separators=(',', ':')))
change_updates = publish_history(DATA, OUT)
from quotes import FUTURES, future_quote
from futures_history import publish as publish_futures_history
futures = json.loads(Path(__file__).with_name('futures_seed.json').read_text())
for root in FUTURES:
    try:
        latest = future_quote(root)
        if latest['time'] >= futures[root]['time']:
            futures[root] = latest
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        pass
publish_futures_history(futures, OUT)
def latest_date(values):
    return max((value for value in values if isinstance(value, str) and value), default=None)


def latest_analyst_stamp(field):
    dates = []
    for stock in stocks.values():
        try:
            stamp = datetime.strptime(stock[field].rsplit(' ', 1)[0], '%b %d, %Y %I:%M:%S %p')
        except ValueError:
            continue
        dates.append(stamp.replace(tzinfo=ZoneInfo('America/New_York')))
    return max(dates).isoformat() if dates else None


universe_status = json.loads((DATA / 'universe_metadata.json').read_text()) if (DATA / 'universe_metadata.json').exists() else {}
data_updates = {
    'universe': universe_status.get('refreshed_at_et'),
    'universeSource': universe_status.get('source'),
    'universeAttempt': universe_status.get('last_attempt_at_et'),
    'universeStatus': universe_status.get('last_attempt_status'),
    'snapshotPricesThrough': latest_date(snapshot['Data As Of'].dropna().astype(str)),
    'snapshot': meta['updated_at_et'],
    'rankings': dates,
    'changes': change_updates,
    'catalog': catalog.get('asOf'),
    'stockHistory': latest_date((row.get('settled') or {}).get('trade') for row in stocks.values()),
    'etfHistory': latest_date((row.get('settled') or {}).get('trade') for row in funds.values()),
    'weeklyRanges': latest_date((row.get('weeklyRanges') or {}).get('through') for row in [*stocks.values(),*funds.values()]),
    'annualYear': end_year,
    'dividends': latest_date((row.get('dividend') or {}).get('trailingAsOf') for row in [*stocks.values(),*funds.values()]),
    'futuresHistory': latest_date((row.get('history') or {}).get('trade') for row in futures.values()),
    'drawdownInputs': latest_date([*stock_monthly['observation_dates'].values(), *fund_monthly['observation_dates'].values()]),
    'analystRatings': latest_analyst_stamp('ratingDate'),
    'analystAttempt': analyst_cache.get('attemptedAt'),
    'analystAttemptResult': {'total': analyst_cache.get('total',0), **analyst_cache.get('succeeded',{})},
    'analystCoverage': {kind: {'fresh': sum((datetime.now(ZoneInfo('America/New_York')) - analyst_stamp(stock.get(field,''))).days <= 4 for stock in stocks.values()), 'total': len(stocks)} for kind,field in [('ratings','ratingDate'),('targets','targetDate')]},
    'priceTargets': latest_analyst_stamp('targetDate'),
    'earnings': latest_date(earnings.get(issuer, {}).get('checked') for issuer in {ISSUER.get(symbol,symbol) for symbol in stocks}),
    'earningsCoverage': {'total': len({ISSUER.get(symbol,symbol) for symbol in stocks}), 'fresh': sum(bool(earnings.get(issuer, {}).get('checked')) and earnings.get(issuer, {}).get('checked','') >= (datetime.now(ZoneInfo('America/New_York')).date()-timedelta(days=5)).isoformat() and earnings.get(issuer, {}).get('date','') >= datetime.now(ZoneInfo('America/New_York')).date().isoformat() for issuer in {ISSUER.get(symbol,symbol) for symbol in stocks})},
    'company': latest_date(row.get('checked') for row in cnn_facts.values()),
    'holdings': latest_date(row.get('date') for row in fund_profiles.values() if row.get('holdings')),
}
(OUT/'data-updates.json').write_text(json.dumps(data_updates, allow_nan=False, separators=(',', ':')))
payload = dict(futures=futures,cagrYear=end_year,stocks=stocks,funds=funds,groups=groups,dates=dates,updated=meta['updated_at_display_et'],
               dataUpdates=data_updates, api=os.environ.get('RANKFOLIO_QUOTE_URL','').rstrip('/'))
(OUT/'etf-catalog.json').write_text(json.dumps(catalog, ensure_ascii=False, allow_nan=False, separators=(',', ':')))
print('RankFolio USD ETF catalog:', len(catalog['rows']))
(OUT/'market.json').write_text(json.dumps(payload,allow_nan=False,separators=(',',':')))
print('RankFolio stocks:',len(stocks),'ETFs:',len(funds),'ranking rows:',[len(g) for g in groups])

# The initial rankings, styles and UI travel in the first CDN response.
page = (OUT/'index.html').read_text().replace('<link rel="preload" href="market.json" as="fetch" crossorigin>', '')
page = page.replace('<link rel="stylesheet" href="style.css">', '<style>' + (OUT/'style.css').read_text() + '</style>')
for asset in ('i18n.js', 'language.js', 'app.js', 'market_tools.js', 'sector_performance.js'):
    page = page.replace(f'<script defer src="{asset}"></script>', '')
initial = json.dumps(payload, allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')
app_script = (OUT/'app.js').read_text().replace("fetch('market.json').then(r=>{if(!r.ok)throw Error();return r.json()})", 'Promise.resolve(' + initial + ')')
script = '\n'.join([(OUT/'i18n.js').read_text(), (OUT/'language.js').read_text(), app_script,
                    (OUT/'market_tools.js').read_text(), (OUT/'sector_performance.js').read_text()])
(OUT/'index.html').write_text(page.replace('</body>', '<script>' + script + '</script></body>'))

callback_dir = OUT / 'api' / 'schwab'
callback_dir.mkdir(parents=True, exist_ok=True)
shutil.copy(Path(__file__).with_name('schwab_callback.html'), callback_dir / 'callback.html')
