"""Optional offline member audit database; no user IP is sent to the vendor.
December 2026 DB-IP City Lite, CC BY 4.0. Verified uncompressed digest from
publisher and SHA256 from the same verified release. Update pin for new releases.
"""
import gzip
import hashlib
import logging
import os
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

URL = 'https://download.db-ip.com/free/dbip-city-lite-2026-12.mmdb.gz'
SHA256 = 'dc396b232a99182db699de768ac8348556b8c6a4c7c5b2bd50620c521560a9dd'
SIZE = 125263009
MAX_COMPRESSED = 64 * 1024 * 1024
DBPATH = str(Path(tempfile.gettempdir()) / 'rankfolio-dbip-city-lite-2026-12.mmdb')
# Do not continue presenting an old database indefinitely.
EXPIRY = 1801440000  # 2027-02-01 UTC
log = logging.getLogger(__name__)
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def install(path=DBPATH, opener=None, clock=time.time):
    """Download bounded compressed bytes, verify uncompressed digest and atomically install."""
    if clock() >= EXPIRY:
        raise ValueError('GeoIP release expired')
    dest = Path(path)
    if dest.is_file() and dest.stat().st_size == SIZE:
        with dest.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()==SHA256:
                return
    opener=opener or urllib.request.build_opener(NoRedirect())
    cpath=outpath=None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as compressed:
            cpath=compressed.name
            with opener.open(urllib.request.Request(URL,headers={'User-Agent':'RankFolio audit DB installer'}),timeout=15) as response:
                n=0;deadline=clock()+90
                while True:
                    if clock()>=deadline:raise TimeoutError('GeoIP download deadline')
                    part=response.read(1024*1024)
                    if not part:break
                    n+=len(part)
                    if n>MAX_COMPRESSED:raise ValueError('GeoIP archive too large')
                    compressed.write(part)
        digest=hashlib.sha256();n=0
        with gzip.open(cpath,'rb') as source,tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as target:
            outpath=target.name
            while True:
                part=source.read(1024*1024)
                if not part:break
                n+=len(part)
                if n>SIZE:raise ValueError('GeoIP database too large')
                digest.update(part);target.write(part)
        if n!=SIZE or digest.hexdigest()!=SHA256:
            raise ValueError('GeoIP release validation failed')
        import geoip2.database
        with geoip2.database.Reader(outpath) as reader:
            if reader.metadata().database_type!='DBIP-City-Lite':
                raise ValueError('Unexpected GeoIP database type')
            sample=reader.city('8.8.8.8')
            if not sample.country.name or not sample.subdivisions.most_specific.name:
                raise ValueError('GeoIP reference lookup failed')
        os.replace(outpath,dest);outpath=None
    finally:
        for name in (cpath,outpath):
            if name:
                try:os.unlink(name)
                except FileNotFoundError:pass

def configure():
    override=os.environ.get('RF_GEOIP_DB')
    if override:return override
    if os.environ.get('RF_DBIP_ENABLED')!='1' or time.time()>=EXPIRY:return None
    def run():
        try:
            install()
            log.warning('RankFolio offline IP-region database verified and ready')
        except Exception as e:
            log.warning('RankFolio offline IP-region database unavailable (%s)',type(e).__name__)
    threading.Thread(target=run,name='member-geoip-bootstrap',daemon=True).start()
    return DBPATH
