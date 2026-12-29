"""Bounded owner-scoped market history memoization, no DB writes or new scheduler.
Cache daily history only for the same completed exchange session. Never join
separate adjustment regimes or pass a stale observation as a fresh candidate.
"""
from collections import OrderedDict
import json
import time
import zlib
from schwab_technical_grades import day_of, sessions_for_day, normalize, daily_bars

MAX_DAILY_BYTES=16*1024*1024
MAX_DAILY_ENTRIES=162
MAX_ENTRY_BYTES=256*1024
MAX_DAILY_AGE=12*3600

class DailyCache:
    def __init__(self, limit=MAX_DAILY_BYTES, entries=MAX_DAILY_ENTRIES):
        self.data=OrderedDict(); self.size=0; self.limit=limit; self.entries=entries
    def get(self,key,now):
        item=self.data.get(key)
        if item is None:return None
        at,encoded=item
        if not 0<=now-at<=MAX_DAILY_AGE:
            self.remove(key);return None
        self.data.move_to_end(key)
        return json.loads(zlib.decompress(encoded))
    def remove(self,key):
        old=self.data.pop(key,None)
        if old:self.size-=len(old[1])
    def put(self,key,payload,now):
        encoded=zlib.compress(json.dumps(payload,allow_nan=False,separators=(',',':')).encode(),3)
        if len(encoded)>min(MAX_ENTRY_BYTES,self.limit):return
        self.remove(key)
        self.data[key]=(now,encoded);self.size+=len(encoded)
        while self.size>self.limit or len(self.data)>self.entries:
            self.remove(next(iter(self.data)))

CACHE=DailyCache()

def cached_daily(get, owner, cutoff, *, cache=CACHE, on_hit=None):
    sessions=sessions_for_day(day_of(cutoff))
    days=[d for d,(_,end) in sessions.items() if end<=cutoff]
    latest=max(days,default=None)
    end=sessions[latest][1] if latest else None
    def read(path, params):
        # Exactly the daily history query used by assess_payload. Never cache
        # 5m/30m or other endpoints; they must be evaluated against current closes.
        if (path!='/marketdata/v1/pricehistory' or params.get('frequencyType')!='daily'
                or params.get('frequency')!=1 or params.get('periodType')!='year'
                or params.get('period')!=20 or params.get('needExtendedHoursData')!='false' or not end):
            return get(path,params)
        key=(owner,params['symbol'],end)
        hit=cache.get(key,cutoff)
        if hit is not None:
            if on_hit is not None:on_hit()
            return hit
        payload=get(path,params)
        # A response missing the most recent completed session must be retried
        # on later cycles rather than cached. Ignore incomplete current-day bar.
        daily=daily_bars(normalize(payload,cutoff),sessions,cutoff)
        if latest in daily and daily[latest][0]==end:
            try:cache.put(key,payload,cutoff)
            except (TypeError,ValueError,OverflowError):pass
        return payload
    return read
