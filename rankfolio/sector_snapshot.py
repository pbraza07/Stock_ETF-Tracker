# Display fallback only. Keep source sectors and ranking inputs unchanged.
DISPLAY_SECTORS={'BRK-A': 'Finance', 'BRK-B': 'Finance', 'BMO': 'Finance', 'COF': 'Finance', 'MRSH': 'Finance', 'ICE': 'Finance', 'PBR': 'Energy', 'VLO': 'Energy', 'MPC': 'Energy', 'PSX': 'Energy', 'CVS': 'Health Care', 'MRNA': 'Health Care', 'GD': 'Industrials', 'PWR': 'Industrials', 'RIO': 'Basic Materials', 'SNOW': 'Technology'}
def display_sector(symbol,stock):
    value=str(stock.get('sector') or '').strip()
    return value if value and value.lower() not in ('unknown','unclassified') else DISPLAY_SECTORS.get(symbol,'Unclassified')

"""Price returns as of the latest common published session."""
from datetime import date, timedelta
from calendar import monthrange
from math import isfinite

def buckets(stocks):
    groups={}
    for ticker,stock in stocks.items():
        groups.setdefault(display_sector(ticker,stock),[]).append(ticker)
    return groups

def price(x):
    return isinstance(x,(float,int)) and isfinite(x) and x>0

def project(stocks,prices):
    session=max((s.get('date') or '' for s in stocks.values()),default='')
    if not session:return
    end=date.fromisoformat(session)
    for ticker,stock in stocks.items():
        out=stock['periodReturns']={}
        if stock.get('date')!=session:continue
        out['1D']=stock.get('change')
        value=stock.get('price')
        if not price(value):continue
        history=prices.get(ticker) or {}
        daily=sorted((date.fromisoformat(d),v) for d,v in history.get('daily',[]) if d<session and price(v))
        monthly={date.fromisoformat(m+'-01'):v for m,v in history.get('monthly',[]) if price(v)}
        if len(daily)>=5 and (end-daily[-5][0]).days<=10 and (end-daily[-1][0]).days<=5:
            out['5D']=round(100*(value/daily[-5][1]-1),4)
        for label,n in [('1M',1),('YTD',0),('1Y',12),('2Y',24),('5Y',60),('10Y',120)]:
            y,m=divmod(end.year*12+end.month-1-n,12)
            cutoff=date(y,m+1,min(end.day,monthrange(y,m+1)[1])) if n else date(y-1,12,31)
            base=next((v for d,v in reversed(daily) if 0<=(cutoff-d).days<=7),None)
            if base is None and n>=12:
                month=cutoff.replace(day=1)
                if cutoff.day!=monthrange(y,m+1)[1]:month=(month-timedelta(days=1)).replace(day=1)
                base=monthly.get(month)
            if base:out[label]=round(100*(value/base-1),4)
