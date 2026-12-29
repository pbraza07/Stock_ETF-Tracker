"""Role-specific RankFolio presentation. No trading or database side effects."""
from html import escape
from collections import defaultdict
from math import isfinite

ADMIN_LAYOUTS=('institutional','heatmap','original')
LAYOUT_COOKIE='__Host-rf_layout'
STRATEGIES=('V1','V2','V3','V4','V4.1')

THEMES="""
/* Restrict theme styles to chosen presentation; Original uses the base CSS. */
body[data-layout]{min-height:100vh}
body[data-layout="institutional"],body[data-layout="heatmap"],body[data-layout="member"],body[data-layout="strategy"]{
  background:var(--bg);color:var(--ink)
}
body[data-layout="institutional"]{--bg:#101d2b;--panel:#162737;--ink:#e9f1f8;--muted:#b2c4d5;--line:#30475a;--accent:#77dbb0;--button:#79d9af;--buttonink:#102d23;--soft:#23394b;--positive:#8be6b7;--negative:#ffad9d;--warn:#443c27;--warnink:#ffe4a8;color-scheme:dark}
body[data-layout="heatmap"]{--bg:#10251d;--panel:#19352a;--ink:#e8f8eb;--muted:#b5d4bc;--line:#3b624e;--accent:#a4efbc;--button:#a4efbc;--buttonink:#132e21;--soft:#244737;--positive:#b9f2c8;--negative:#ffb7a5;--warn:#453b27;--warnink:#ffe4a8;color-scheme:dark}
body[data-layout="member"]{--bg:#ecf3fb;--panel:#fff;--ink:#17365d;--muted:#4e6986;--line:#d6e4f4;--accent:#205da7;--button:#205da7;--buttonink:#fff;--soft:#dceafb;--positive:#08734a;--negative:#a92e38;--warn:#fff0d4;--warnink:#714814;color-scheme:light}
body[data-layout="strategy"]{--bg:#eeebf8;--panel:#fff;--ink:#302650;--muted:#625778;--line:#ded7ef;--accent:#674aab;--button:#664aa7;--buttonink:#fff;--soft:#e8e1f7;--positive:#087354;--negative:#a2364d;--warn:#fff0d8;--warnink:#694b1c;color-scheme:light}
body[data-layout]:not([data-layout="original"]) .panel{background:var(--panel);border-color:var(--line);box-shadow:none;color:var(--ink)}
body[data-layout]:not([data-layout="original"]) header{border-bottom:1px solid var(--line);padding-bottom:16px;margin-bottom:24px}
body[data-layout]:not([data-layout="original"]) .brand b,body[data-layout]:not([data-layout="original"]) a{color:var(--accent)}
body[data-layout]:not([data-layout="original"]) .muted,body[data-layout]:not([data-layout="original"]) small{color:var(--muted)}
body[data-layout]:not([data-layout="original"]) button,body[data-layout]:not([data-layout="original"]) .btn{background:var(--button);color:var(--buttonink)}
body[data-layout]:not([data-layout="original"]) .subtle,body[data-layout]:not([data-layout="original"]) .tabs a{background:var(--soft);color:var(--ink)}
body[data-layout]:not([data-layout="original"]) .tabs a[aria-current=page]{background:var(--button);color:var(--buttonink)}
body[data-layout]:not([data-layout="original"]) input,body[data-layout]:not([data-layout="original"]) select{background:var(--panel);color:var(--ink);border-color:var(--line)}
body[data-layout]:not([data-layout="original"]) th,body[data-layout]:not([data-layout="original"]) td{border-color:var(--line)}
body[data-layout]:not([data-layout="original"]) .notice{background:var(--warn);color:var(--warnink)}
body[data-layout]:not([data-layout="original"]) .positive{color:var(--positive)}
body[data-layout]:not([data-layout="original"]) .negative{color:var(--negative)}
body[data-layout="institutional"] main,body[data-layout="heatmap"] main{max-width:1380px}
body[data-layout="member"] main{max-width:980px}
body[data-layout="strategy"] main{max-width:1240px}
.layout-controls{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 0 22px}
.layout-controls form{display:flex;gap:7px;align-items:center;flex-wrap:wrap}
.layout-controls button{font-size:13px}
.layout-controls button[aria-pressed=true]{outline:2px solid currentColor;outline-offset:2px}
.layout-controls .legacy-link{margin-left:auto;font-size:13px}
.layout-metrics,.strategy-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:0 0 18px}
.strategy-grid{grid-template-columns:repeat(5,minmax(0,1fr))}
.metric{border:1px solid var(--line,#d5e3e0);background:var(--panel,#fff);padding:15px;border-radius:12px;min-width:0}
.metric strong{display:block;font-size:clamp(19px,2vw,27px);line-height:1.25;margin:4px 0;font-variant-numeric:tabular-nums}
.metric small{display:block;line-height:1.4}
.heatmap-panel{margin-bottom:18px}
.heatmap-header{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:8px}
.heatmap-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));gap:10px;margin-top:12px}
.heatmap-grid a.tile{display:flex;flex-direction:column;gap:5px;padding:16px;border-radius:10px;min-height:96px;border:1px solid white;color:#fff;font-weight:600}
.heatmap-grid .tile strong{font-size:23px;color:#fff;line-height:1.3}
.heatmap-grid .tile small{color:#f3f7f5}
.heatmap-grid .gain-high{background:#176743}.heatmap-grid .gain{background:#285c46}
.heatmap-grid .loss-high{background:#943d37}.heatmap-grid .loss{background:#75463a}
.heatmap-grid .flat{background:#435c52}.heatmap-grid .missing{background:#48565a}
.heatmap-grid a[aria-current=true]{outline:3px solid #f8e4ad;outline-offset:2px}
.positive{color:#086e49}.negative{color:#ad2929}
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #e4ae50;outline-offset:3px}
@media(max-width:740px){.strategy-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.layout-controls .legacy-link{margin-left:0}.heatmap-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:500px){.layout-metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.metric{padding:11px}.layout-controls button{padding:9px}.heatmap-grid .tile{padding:12px}body[data-layout="member"] header{position:static}body[data-layout="member"] nav{gap:9px;font-size:14px}}
"""

def presentation(role, preference, section):
    # Layout selection cannot change access permissions. Scorecard 04 is
    # automatic unless admin explicitly chooses Original for all portal pages.
    if role=='admin':
        if preference=='original':return 'original'
        if section=='scorecard':return 'strategy'
        return preference if preference in ('institutional','heatmap') else 'institutional'
    return 'strategy' if role=='reader' and section=='scorecard' else 'member'

def _num(v):
    return v if type(v) in (int,float) and isfinite(v) else None

def _fmt(v):
    return '—' if v is None else f'{v:+.2f}%'

def _e(v):return escape(str(v),quote=True)

def _metric(label,value,detail='',polarity=''):
    return '<div class="metric"><small>'+_e(label)+'</small><strong class="'+polarity+'">'+_e(value)+'</strong><small>'+_e(detail)+'</small></div>'

def market_metrics(rows):
    changes=[r['change'] for r in rows if _num(r.get('change')) is not None]
    if not rows:return ''
    return '<div class="layout-metrics">'+_metric('Tracked stocks',len(rows),'Current ranking')+_metric('Advancing',sum(v>0 for v in changes),f'{len(changes)} stocks with day change','positive')+_metric('Declining',sum(v<0 for v in changes),f'{len(changes)} stocks with day change','negative')+'</div>'

def sector_heatmap(rows,mode,selected,search=''):
    from urllib.parse import urlencode
    sectors=defaultdict(list)
    for r in rows:
        if r.get('sector'):sectors[r['sector']].append(_num(r.get('change')))
    if not sectors:return ''
    out=['<section class="panel heatmap-panel"><div class="heatmap-header"><h2>Sector heatmap</h2><small>Equal-weight average daily change of tracked stocks in this ranking</small></div><div class="heatmap-grid">']
    for sector,values in sorted(sectors.items()):
        known=[v for v in values if v is not None];mean=sum(known)/len(known) if known else None
        cls='missing' if mean is None else 'gain-high' if mean>=1 else 'gain' if mean>0 else 'loss-high' if mean<=-1 else 'loss' if mean<0 else 'flat'
        href='/?'+urlencode({'mode':mode,'sector':sector,'search':search})
        out.append('<a class="tile '+cls+'" href="'+_e(href)+'"'+(' aria-current="true"' if selected==sector else '')+'><span>'+_e(sector)+'</span><strong>'+_fmt(mean)+'</strong><small>'+str(len(known))+' of '+str(len(values))+' with data</small></a>')
    return ''.join(out)+'</div></section>'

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
