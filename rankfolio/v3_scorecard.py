"""Read-only private forward-paper results in the public scorecard's row format."""
import time

from broker_settings import sql
from order_worker import rows
from schwab_card_quotes import ORIGIN, ERRORS, TOKEN, RENEW_BEFORE_SECONDS, quote_owner, quote_session, reply
from schwab_live_view import number


def scorecard_row(record):
    p=record['payload']
    o=record.get('outcome') or {}
    valid=lambda k: o.get(k) if number(o.get(k)) else None
    entry=valid('entry')
    # A partial/gapped model may have an observed entry, but not a trustworthy latest P/L.
    status='target' if valid('exitAt') and valid('exitPrice') and valid('netReturn') is not None else 'open' if entry else 'pending'
    unsafe=bool(o.get('partial') or o.get('reason') or o.get('unavailable'))
    result=dict(id=f"v3-paper/{p['symbol']}/{p['barAt']}", symbol=p['symbol'],
        cohort='v3-paper',strategyVersion='V3',entryRules='v3-composite-1',
        publishedAt=p['publishedAt'], scores=p.get('scores') or {}, compositeScore=p.get('score'),
        status=status,entryPrice=entry,entryAt=valid('entryAt'),profitExitPrice=valid('target'),
        profitStrategy=o.get('strategy'),priorYearHigh=valid('priorYearHigh'), markAt=valid('markAt'),markPrice=valid('markPrice'),
        exitAt=valid('exitAt'),exitPrice=valid('exitPrice'),netReturn=None if unsafe else valid('netReturn'),
        peakReturn=valid('peakReturn'),peakDate=o.get('peakDate'))
    if unsafe:
        result['reason']={'entry-bar':'Awaiting first completed Schwab entry bar',
            'daily-history':'Awaiting Schwab daily history','bar-gap':'Replay paused at missing five-minute bar'}.get(o.get('reason'),'Incomplete Schwab price history')
    if status=='target' and unsafe:
        result['status']='open'
    return result


def snapshot(owner):
    data=rows(f"""SELECT payload,outcome FROM rankfolio.v3_paper_signal
        WHERE owner_id='{owner}' ORDER BY (payload->>'publishedAt')::bigint DESC""")
    enabled=sql(f"""SELECT CASE WHEN v3_sim_enabled_at IS NULL THEN 'off' ELSE 'on' END
         FROM rankfolio.trading_settings WHERE owner_id='{owner}';""")=='on'
    result=dict(rows=[scorecard_row(r) for r in data],enabled=enabled,updatedAt=int(time.time()))
    paper=rows(f"""SELECT payload,outcome FROM rankfolio.v4_paper_signal WHERE owner_id='{owner}'
        ORDER BY (payload->>'publishedAt')::bigint DESC""")
    result['v4']=dict(rows=[],enabled=sql(f"""SELECT CASE WHEN v4_sim_enabled_at IS NOT NULL THEN 'on'
        ELSE 'off' END FROM rankfolio.trading_settings WHERE owner_id='{owner}'""")=='on')
    for item in paper:
        row=scorecard_row(item)
        row.update(id=row['id'].replace('v3-paper/','v4-paper/'),cohort='v4-paper',strategyVersion='V4',entryRules='v4-precision-1')
        result['v4']['rows'].append(row)
    result['independent']=rows(f"""SELECT payload,outcome FROM rankfolio.independent_paper
        WHERE owner_id='{owner}' ORDER BY bar DESC,symbol""")
    for item in rows(f"""SELECT v1_sim_at IS NOT NULL AS v1,v2_sim_at IS NOT NULL AS v2
        FROM rankfolio.trading_settings WHERE owner_id='{owner}'"""):
        for key in ('v1','v2'):result[key]=dict(enabled=item[key],rows=[])
    for item in rows(f"""SELECT version,payload,outcome FROM rankfolio.classic_paper
        WHERE owner_id='{owner}' ORDER BY (payload->>'publishedAt')::bigint DESC"""):
        p=item['payload']
        key=item['version'].lower()
        row=scorecard_row(item)
        row.update(id=p['id'],cohort=key+'-paper',strategyVersion=item['version'],entryRules=p['entryRules'])
        result.setdefault(key,dict(enabled=False,rows=[]))['rows'].append(row)
    return result


def request(handler):
    if handler.headers.get('Origin')!=ORIGIN:
        return reply(handler,403,{'error':'Origin rejected'})
    auth=handler.headers.get('Authorization','')
    if not auth.startswith('Bearer '):
        return reply(handler,401,{'error':'Connect Schwab'})
    try:
        token=auth[7:]
        owner=quote_owner(token,int(time.time()))
        if not owner:
            return reply(handler,401,{'error':'Connect Schwab'})
        if int(handler.headers.get('Content-Length','0'))>128:
            return reply(handler,400,{'error':'Invalid scorecard request'})
        result=snapshot(owner)
        match=TOKEN.fullmatch(token)
        now=int(time.time())
        renewal=quote_session(match[1],now) if int(match[2])-now<=RENEW_BEFORE_SECONDS else None
        return reply(handler,200,result,renewed_session=renewal)
    except ERRORS:
        return reply(handler,503,{'error':'V3 scorecard unavailable'})
