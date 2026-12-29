# Display fallback only. Keep source sectors and ranking inputs unchanged.
DISPLAY_SECTORS={'BRK-A': 'Finance', 'BRK-B': 'Finance', 'BMO': 'Finance', 'COF': 'Finance', 'MRSH': 'Finance', 'ICE': 'Finance', 'PBR': 'Energy', 'VLO': 'Energy', 'MPC': 'Energy', 'PSX': 'Energy', 'CVS': 'Health Care', 'MRNA': 'Health Care', 'GD': 'Industrials', 'PWR': 'Industrials', 'RIO': 'Basic Materials', 'SNOW': 'Technology'}
def display_sector(symbol,stock):
    value=str(stock.get('sector') or '').strip()
    return value if value and value.lower() not in ('unknown','unclassified') else DISPLAY_SECTORS.get(symbol,'Unclassified')

from html import escape
from math import isfinite
STRATEGIES=('V1','V2','V3','V4','V4.1')
PERIODS={'1D':'Day','5D':'Week','1M':'1M','YTD':'YTD','1Y':'1Y','2Y':'2Y','5Y':'5Y','10Y':'10Y'}
THEMES="""
body{background:#e5eff3;color:#16172d}main{background:white;min-height:100vh;max-width:1040px}
.brand{font-size:30px;font-weight:900}.brand b{display:inline-block;width:9px;height:17px;background:#00a995;box-shadow:12px -7px #00a995,24px -14px #00a995;margin:16px 29px 0 0;border-radius:2px}
.tabs a{flex:1;text-align:center;display:grid;place-items:center;min-width:0;font-size:clamp(12px,2vw,16px);padding:12px 3px;overflow-wrap:anywhere}
.stock{border:1px solid #c4ddda;border-radius:14px;padding:14px;margin:10px 0;background:#f8fcfb}
.stock:first-of-type{border:2px solid #007970}.stock h2{margin:0 0 5px}.stock strong{font-size:25px}
.heat{display:grid;grid-template-columns:repeat(auto-fit,minmax(86px,1fr));gap:4px}
.heat div{padding:12px 2px;border-radius:6px;text-align:center;font-variant-numeric:tabular-nums}
.strategy-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}.metric{border:1px solid #c4ddda;padding:12px;border-radius:10px}.metric strong{display:block}
.positive{color:#066843}.negative{color:#ad2929}.row>*{min-width:0}.filters{display:grid;grid-template-columns:1fr 1fr;gap:8px}.filters label{margin:0;min-width:0}.filters select,.filters input{padding:10px 5px;font-weight:400}
"""
def _num(v):
    return v if type(v) in (int,float) and isfinite(v) else None

def _fmt(v):
    return '—' if v is None else f'{v:+.2f}%'

def _e(v):return escape(str(v),quote=True)

def _metric(label,value,detail='',polarity=''):
    return '<div class="metric"><small>'+_e(label)+'</small><strong class="'+polarity+'">'+_e(value)+'</strong><small>'+_e(detail)+'</small></div>'

def strategy_metrics(rows, label):
    out=['<div class="strategy-grid" aria-label="'+_e(label)+'">']
    for strategy in STRATEGIES:
        group=[r for r in rows if r.get('strategy')==strategy]
        returns=[v for r in group if (v:=_num(r.get('pnl'))) is not None]
        avg=sum(returns)/len(returns) if returns else None
        pol='positive' if avg is not None and avg>0 else 'negative' if avg is not None and avg<0 else ''
        detail=f'{len(returns)} of {len(group)} with return'
        out.append(_metric(strategy,_fmt(avg),detail,pol))
    return ''.join(out)+'</div><p class="muted">Average return across scored open records, not capital-weighted portfolio performance.</p>'

def market_cards(rows,mode,sector,search,period,order,updated):
    def options(pairs,chosen):
        return ''.join(f'<option value="{_e(k)}"{" selected" if k==chosen else ""}>{_e(v)}</option>' for k,v in pairs)
    groups=sorted({r['sector'] for r in rows})
    choices=[('','All sectors'),('@heat','All sectors · Heatmap')]+[(g,g) for g in groups]
    heat=sector=='@heat'
    orders=[('high','Highest first'),('low','Lowest first')]
    if not heat:orders.insert(0,('rank','Model rank'))
    if order not in dict(orders):order=orders[0][0]
    if period not in PERIODS:period='1D'
    form=f"""<form class="filters" method="get" action="/"><input type="hidden" name="mode" value="{mode}">
    <input name="search" aria-label="Search stocks" placeholder="Search stocks, e.g. MSFT" value="{_e(search)}">
    <select name="sector" aria-label="Sector">{options(choices,sector)}</select>
    <label>Return period<select name="period">{options(PERIODS.items(),period)}</select></label>
    <label>Sort by<select name="order">{options(orders,order)}</select></label><button>Apply</button></form>"""
    rows=[r for r in rows if (heat or not sector or r['sector']==sector) and search.casefold() in (r['symbol']+' '+r['name']).casefold()]
    def value(r):return _num(r['periods'].get(period))
    if order!='rank':rows.sort(key=lambda r:(value(r) is None,(value(r) or 0)*(-1 if order=='high' else 1),r['symbol']))
    else:rows.sort(key=lambda r:(r['rank'] is None,r['rank'] or 0,r['symbol']))
    out=[form,f'<p class="muted">{len(rows)} stocks · {_e(updated)} · Week = 5 sessions · Long ranges may use prior month-end · — unavailable</p>']
    for g in groups if heat else ['']:
        items=[r for r in rows if not heat or r['sector']==g]
        if not items:continue
        if heat:out.append(f'<h2>{_e(g)} · {len(items)}</h2><div class="heat">')
        for r in items:
            v=value(r);symbol=_e(r['symbol']);name=_e(r['name'])
            if heat:
                scale=dict(zip(PERIODS,[4,8,15,30,45,75,150,300]))[period]
                i=min(3,int(4*((abs(v or 0)/scale)**0.5)))
                bg='#edf0f3' if v is None else '#d9e0e5' if not v else (['#d6f6e6','#8fdfb9','#137750','#06472e'] if v>0 else ['#ffe1df','#ffa7a2','#b43939','#731a28'])[i]
                ink='white' if i>=2 else '#132332'
                out.append(f'<div title="{name}" style="color:{ink};background:{bg}"><b>{symbol}</b><br>{_fmt(v)}</div>')
            else:
                price='—' if r['price'] is None else f"${r['price']:,.2f}"
                tone='positive' if (v or 0)>0 else 'negative' if v else ''
                rank='' if r['rank'] is None else f"#{r['rank']} "
                out.append(f'<article class="stock"><h2>{rank}{name}</h2>{symbol} · {_e(r["sector"])}<p><strong>{price}</strong> &nbsp; {PERIODS[period]} <b class="{tone}">{_fmt(v)}</b></p></article>')
        if heat:out.append('</div>')
    return ''.join(out)
