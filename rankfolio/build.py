"""Publish only RankFolio public assets and MarketScope stock research fields."""
import json
import math
import os
import shutil
import sys
from pathlib import Path
from datetime import date
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from current_stock_ranks import rank_snapshot
from company_calendar import calendar, ISSUER
from dividends import dividend_data, merge_records
from eodhd_funds import SOURCE, cagr, fund_profile, load as load_eodhd
from funds import fund_data
from history import publish_history
from historical_drawdown import dated_drawdown
from top12_data import load_monthly
from price_history import publish as publish_prices

DATA = ROOT / 'data'
OUT = ROOT / 'rankfolio-dist'
OUT.mkdir(exist_ok=True)
for asset in ('index.html','style.css','app.js','market_tools.js','signal-sw.js','manifest.webmanifest','rankfolio-touch.png','rankfolio-192.png','rankfolio-512.png'):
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

stocks, funds = {}, {}
for row in snapshot[snapshot.Type.isin(['Stock', 'ETF'])].fillna('').to_dict('records'):
    symbol = row['Symbol']
    instruments = funds if row['Type'] == 'ETF' else stocks
    instruments[symbol] = dict(kind=row['Type'], cagr=[annualized(row,n) for n in (1,5,10,20)],name=row['Name'], sector=row['Sector'], price=number(row['Price']),
                          targets={key.lower():number(row.get('Price Target '+key)) for key in ('Low','Average','High')},
                          targetDate=row.get('Price Target Updated ET') or '', targetSource=row.get('Price Target Source') or '',
                          rating=row.get('Analyst Rating') or 'Not Rated', ratingSource=row.get('Rating Source') or '',
                          ratingDate=row.get('Rating Updated ET') or '', change=number(row['1D']), date=row['Data As Of'], cap=number(row['MarketCap']),
                          returns=[number(row[key]) for key in ('1M','3M','6M','YTD')])
ranked, date, _ = rank_snapshot(snapshot, 'Sustained momentum')
leaders = []
for row in ranked.sort_values(['Sector rank','Score','Symbol'],ascending=[True,False,True]).to_dict('records'):
    leaders.append(dict(symbol=row['Symbol'], rank=int(row['Sector rank']), score=number(row['Score']),
                        sector=row['Sector'], driver=f"Momentum score {row['Score']:.1f}/100 across 1, 3 and 6 months."))
groups = [leaders]
dates = [str(date.date())]
scores = pd.read_csv(DATA / 'rankfolio_sector_scores.csv', dtype={'Maximum Drawdown Trough': 'string'}).set_index('Symbol')
years = sorted(c for c in snapshot if c.isdigit() and len(c) == 4)
monthly = load_monthly(stocks, years, remote=False)['returns']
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
eodhd = load_eodhd()
for symbol, fund in funds.items():
    snapshot = eodhd.get(symbol, {})
    days = snapshot.get('daily', {})
    trade = days.get('chart', {}).get('trade', '')
    if trade and trade >= fund['date']:
        fund.update(price=days['chart']['close'], date=trade, change=number(days['change']), priceSource=SOURCE)
        fund['returns'] = [number(days['returns'].get(period, original))
                           for period, original in zip(('1M', '3M', '6M', 'YTD'), fund['returns'])]
    provider_cagr = cagr(snapshot, end_year, (1, 5, 10, 20))
    fund['cagr'] = [original if value is None else value for original, value in zip(fund['cagr'], provider_cagr)]

for symbol, instrument in {**stocks, **funds}.items():
    dividend = dividends[symbol]
    provider = eodhd.get(symbol, {}) if symbol in funds else {}
    distributions = provider.get('dividends')
    if distributions:
        dividend = merge_records(dividend, distributions, date.today())
    profile = provider.get('fundamentals', {})
    if dividend.get('status') == 'reported' and profile.get('frequency'):
        dividend = {**dividend, 'frequency': profile['frequency']}
    instrument['dividend'] = dividend
    trailing = 0 if dividend.get('status') == 'none' else dividend.get('trailingCash')
    price = instrument['price']
    instrument['dividendYield'] = number(100 * trailing / price) if trailing is not None and price and price > 0 else None
    reported = number(profile.get('dividendYield'))
    if reported is not None and reported >= 0 and (not distributions or instrument['dividendYield'] is None):
        instrument['dividendYield'] = reported
        instrument['yieldSource'] = SOURCE

holdings_dir = OUT / 'funds'
holdings_dir.mkdir(exist_ok=True)
for symbol, info in fund_data(funds).items():
    instrument = funds[symbol]
    info = fund_profile(info, eodhd.get(symbol, {}))
    # The ETF dataset stores its full fund name in Sector.
    instrument['name'] = info.get('name') or instrument['sector']
    instrument['sector'] = info.get('category') or 'Unclassified'
    instrument['assets'] = info.get('assets')
    instrument['assetClass'] = info.get('assetClass')
    if info.get('sectors'):
        instrument['topSector'] = max(info['sectors'], key=lambda sector: sector[1])
    (holdings_dir / (symbol + '.json')).write_text(json.dumps(info, ensure_ascii=False, allow_nan=False, separators=(',', ':')))
fund_returns = load_monthly(funds, years, remote=False)['returns']
for symbol, fund in funds.items():
    observations = pd.Series(fund_returns[symbol], dtype=float).sort_index()
    adjusted = eodhd.get(symbol, {}).get('daily', {}).get('adjustedMonths', {})
    if len(adjusted) > len(observations) and (observations.empty or max(adjusted) >= str(observations.index.max())[:7]):
        observations = pd.Series(adjusted, dtype=float).sort_index().pct_change().dropna()
    if len(observations) >= 12:
        value, trough = dated_drawdown(observations)
        fund['drawdown'] = dict(value=number(value), trough=trough)
for symbol, stock in stocks.items():
    stock['cnn'] = cnn_facts.get(symbol, {})
    stock['business'] = summaries.get(symbol, '')
    stock['earnings'] = earnings.get(ISSUER.get(symbol, symbol), {})
meta = json.loads((DATA / 'snapshot_metadata.json').read_text())
publish_prices({**stocks, **funds}, OUT, eodhd=eodhd)
publish_history(DATA, OUT)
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
payload = dict(futures=futures,cagrYear=end_year,stocks=stocks,funds=funds,groups=groups,dates=dates,updated=meta['updated_at_display_et'],
               api=os.environ.get('RANKFOLIO_QUOTE_URL','').rstrip('/'))
(OUT/'market.json').write_text(json.dumps(payload,allow_nan=False,separators=(',',':')))
print('RankFolio stocks:',len(stocks),'ETFs:',len(funds),'ranking rows:',[len(g) for g in groups])

# The initial rankings, styles and UI travel in the first CDN response.
page = (OUT/'index.html').read_text().replace('<link rel="preload" href="market.json" as="fetch" crossorigin>', '')
page = page.replace('<link rel="stylesheet" href="style.css">', '<style>' + (OUT/'style.css').read_text() + '</style>')
page = page.replace('<script defer src="app.js"></script><script defer src="market_tools.js"></script>', '')
initial = json.dumps(payload, allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')
script = (OUT/'app.js').read_text().replace("fetch('market.json').then(r=>{if(!r.ok)throw Error();return r.json()})", 'Promise.resolve(' + initial + ')')
script += '\n' + (OUT/'market_tools.js').read_text()
(OUT/'index.html').write_text(page.replace('</body>', '<script>' + script + '</script></body>'))
