"""A global, owner-authenticated request marker. No trading or provider credentials."""
import json
import time
from broker_settings import sql


def status():
    return json.loads(sql("""SELECT json_build_object('requestId',request_id,'requestedAt',extract(epoch FROM requested_at)::bigint) FROM rankfolio.public_history_refresh WHERE singleton;""") or '{}')


def enqueue():
    # One global request per 60 minutes; concurrent users share the same job.
    return json.loads(sql("""INSERT INTO rankfolio.public_history_refresh(singleton,request_id,requested_at)
      VALUES(true,extract(epoch FROM clock_timestamp())::bigint,now())
      ON CONFLICT(singleton) DO UPDATE SET request_id=CASE WHEN public_history_refresh.requested_at<now()-interval '60 minutes' THEN excluded.request_id ELSE public_history_refresh.request_id END,
      requested_at=CASE WHEN public_history_refresh.requested_at<now()-interval '60 minutes' THEN excluded.requested_at ELSE public_history_refresh.requested_at END
      RETURNING json_build_object('requestId',request_id,'requestedAt',extract(epoch FROM requested_at)::bigint);"""))


def request(handler):
    from schwab_card_quotes import ORIGIN, ERRORS, quote_owner, reply
    if handler.headers.get('Origin')!=ORIGIN:return reply(handler,403,{'error':'Origin rejected'})
    auth=handler.headers.get('Authorization','')
    try:
        if not auth.startswith('Bearer ') or not quote_owner(auth[7:],int(time.time())):
            return reply(handler,401,{'error':'Connect your RankFolio device first.'})
        n=int(handler.headers.get('Content-Length','0'))
        if n>256 or n<0:return reply(handler,400,{'error':'Invalid request'})
        if n:handler.rfile.read(n)
        return reply(handler,202,enqueue())
    except ERRORS:return reply(handler,503,{'error':'Historical refresh queue unavailable.'})
