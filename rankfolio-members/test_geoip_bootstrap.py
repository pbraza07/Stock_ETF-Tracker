import gzip
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from types import SimpleNamespace,ModuleType
import sys
import geoip_bootstrap as g

class GeoBootstrapTest(unittest.TestCase):
    def test_verified_file_only_and_no_network_when_cached(self):
        raw=b'tiny synthetic database fixture'
        opener=Mock();opener.open.return_value=io.BytesIO(gzip.compress(raw))
        reader=Mock();reader.__enter__=Mock(return_value=reader);reader.__exit__=Mock(return_value=False)
        reader.metadata.return_value=SimpleNamespace(database_type='DBIP-City-Lite')
        reader.city.return_value=SimpleNamespace(country=SimpleNamespace(name='Test country'),subdivisions=SimpleNamespace(most_specific=SimpleNamespace(name='Test region')))
        pkg=ModuleType('geoip2');db=ModuleType('geoip2.database');db.Reader=Mock(return_value=reader);pkg.database=db
        with tempfile.TemporaryDirectory() as d,patch.multiple(g,SIZE=len(raw),SHA256=hashlib.sha256(raw).hexdigest()),patch.dict(sys.modules,{'geoip2':pkg,'geoip2.database':db}):
            target=Path(d)/'city.mmdb'
            g.install(str(target),opener=opener,clock=lambda:0)
            self.assertEqual(target.read_bytes(),raw)
            self.assertEqual(opener.open.call_args.args[0].full_url,g.URL)
            g.install(str(target),opener=opener,clock=lambda:0)
            self.assertEqual(opener.open.call_count,1)
            target.unlink()
            opener.open.return_value=io.BytesIO(gzip.compress(b'bad'))
            with self.assertRaises(ValueError):g.install(str(target),opener=opener,clock=lambda:0)
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_expiry_no_network(self):
        opener=Mock()
        with self.assertRaises(ValueError):g.install(opener=opener,clock=lambda:g.EXPIRY)
        opener.open.assert_not_called()
