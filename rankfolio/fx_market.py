"""FX history in quote currency per unit of base currency."""
from datetime import datetime, timezone

RANGES = {'1D':('1d','5m'), '5D':('5d','30m'), '1W':('5d','1h'), '1M':('1mo','1d'),
          'YTD':('ytd','1d'), '1Y':('1y','1d'), '5Y':('5y','1wk'), '10Y':('10y','1mo')}


def rates(base, target, period, chart, bucket):
    history, interval = RANGES[period]
    def leg(code):
        result = chart('USD'+code+'=X', interval, history, bucket)
        values = {}
        for t,p in zip(result['timestamp'],result['indicators']['quote'][0]['close']):
            if p and p>0:
                key = t if interval.endswith(('m','h')) else datetime.fromtimestamp(t,timezone.utc).date().isoformat()
                values[key] = (t,p)
        return result['meta'],values
    source, dest = (leg(c) if c!='USD' else ({}, {}) for c in (base,target))
    keys = source[1].keys() & dest[1].keys() if base!='USD' and target!='USD' else (source[1] or dest[1]).keys()
    points = []
    for k in sorted(keys):
        a,b = source[1].get(k,(0,1)),dest[1].get(k,(0,1))
        points.append([max(a[0],b[0]), b[1]/a[1]])
    return dict(rate=dest[0].get('regularMarketPrice',1)/source[0].get('regularMarketPrice',1),
                time=min(m['regularMarketTime'] for m in (source[0],dest[0]) if m), points=points)
