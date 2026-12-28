"""Account-scoped settings mirror. Accepts no account IDs or settings writes."""
import time
from broker_settings import settings, SECTORS
from schwab_card_quotes import ORIGIN, ERRORS, TOKEN, RENEW_BEFORE_SECONDS, quote_owner, quote_session, reply

def request(handler):
    if handler.headers.get('Origin')!=ORIGIN:
        return reply(handler,403,{'error':'Origin rejected'})
    auth=handler.headers.get('Authorization','')
    if not auth.startswith('Bearer '):
        return reply(handler,401,{'error':'Connect Schwab'})
    try:
        token=auth[7:]
        now=int(time.time())
        owner=quote_owner(token,now)
        if not owner:
            return reply(handler,401,{'error':'Connect Schwab'})
        if int(handler.headers.get('Content-Length','0'))!=0:
            return reply(handler,400,{'error':'Read only'})
        saved=settings(owner,saved_only=True)
        match=TOKEN.fullmatch(token)
        renewal=quote_session(match[1],now) if int(match[2])-now<=RENEW_BEFORE_SECONDS else None
        from connection_manager import status
        try:connection=status(owner,match[1])
        except ERRORS:connection=None
        return reply(handler,200,dict(saved=saved,sectors=SECTORS,connection=connection),renewed_session=renewal)
    except ERRORS:
        return reply(handler,503,{'error':'Saved settings unavailable'})
