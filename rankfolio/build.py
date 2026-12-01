"""Publish only RankFolio public assets and MarketScope stock research fields."""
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
from history import publish_history
from price_history import publish as publish_prices

DATA = ROOT / 'data'
OUT = ROOT / 'rankfolio-dist'
OUT.mkdir(exist_ok=True)
for asset in ('index.html','style.css','app.js','manifest.webmanifest','rankfolio-touch.png','rankfolio-192.png','rankfolio-512.png'):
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

stocks = {}
for row in snapshot[snapshot.Type.eq('Stock')].fillna('').to_dict('records'):
    symbol = row['Symbol']
    stocks[symbol] = dict(cagr=[annualized(row,n) for n in (1,5,10,20)],name=row['Name'], sector=row['Sector'], price=number(row['Price']),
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
for kind in ('Recession','Max Profit'):
    path = DATA / ('top12_' + kind.lower().replace(' ','_') + '_history.json')
    runs = json.loads(path.read_text()).get('runs',[]) if path.exists() else []
    rows = []
    observed = None
    for run in reversed(runs):
        holdings = run.get('Holdings') or []
        meta = run.get('Metadata') or {}
        if meta.get('Selection Policy') != 'Top 5 per sector' or not holdings:
            continue
        if not all({'Rank','Symbol','Sector',kind+' Score'} <= set(h) for h in holdings):
            continue
        counts = {}
        for h in sorted(holdings,key=lambda h: float(h['Rank'])):
            sector,sym = h['Sector'],h['Symbol']
            counts[sector] = counts.get(sector,0)+1
            stocks.setdefault(sym, dict(name=h.get('Name') or sym,sector=sector,returns=[]))
            rows.append(dict(symbol=sym,rank=counts[sector],sector=sector,score=number(h[kind+' Score']),
                             driver=h.get('Why Selected') or f"Selected by the {kind} model.",
                             drawdown=number(h.get('Maximum Drawdown %')),modelRank=h['Rank']))
        observed = meta.get('Ranking Generated') or run.get('Timestamp')
        break
    groups.append(rows)
    dates.append(observed)
summaries = {}
for line in Path(__file__).with_name('business.txt').read_text().splitlines():
    symbols, description = line.split('|', 1)
    summaries.update(dict.fromkeys(symbols.split(), description))
earnings = calendar(stocks)
for symbol, stock in stocks.items():
    stock['business'] = summaries.get(symbol, '')
    stock['earnings'] = earnings.get(ISSUER.get(symbol, symbol), {})
meta = json.loads((DATA / 'snapshot_metadata.json').read_text())
publish_prices(stocks, OUT)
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
payload = dict(futures=futures,cagrYear=end_year,stocks=stocks,groups=groups,dates=dates,updated=meta['updated_at_display_et'],
               api=os.environ.get('RANKFOLIO_QUOTE_URL','').rstrip('/'))
(OUT/'market.json').write_text(json.dumps(payload,allow_nan=False,separators=(',',':')))
print('RankFolio stocks:',len(stocks),'ranking rows:',[len(g) for g in groups])

# The initial rankings, styles and UI travel in the first CDN response.
page = (OUT/'index.html').read_text().replace('<link rel="preload" href="market.json" as="fetch" crossorigin>', '')
page = page.replace('<link rel="stylesheet" href="style.css">', '<style>' + (OUT/'style.css').read_text() + '</style>')
page = page.replace('<script defer src="app.js"></script>', '')
initial = json.dumps(payload, allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')
script = (OUT/'app.js').read_text().replace("fetch('market.json').then(r=>{if(!r.ok)throw Error();return r.json()})", 'Promise.resolve(' + initial + ')')
(OUT/'index.html').write_text(page.replace('</body>', '<script>' + script + '</script></body>'))
