import csv, io, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.stream import StreamController
import server

class FinalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=server.DB; self.stream=server.STREAM
        server.DB=Path(self.tmp.name)/'local.db'; server.STREAM=StreamController()
        self.c=TestClient(server.app); self.c.__enter__()
    def tearDown(self):
        self.c.__exit__(None,None,None);server.DB=self.db;server.STREAM=self.stream;self.tmp.cleanup()
    def test_archive_reports(self):
        self.assertEqual(self.c.get('/api/archive').json(),[])
        d=self.c.post('/api/stream/start',json={'mode':'demo','capital':10000}).json(); sid=d['session_id']
        for _ in range(35):server.STREAM.tick()
        self.c.post('/api/stream/stop',json={})
        entries=self.c.get('/api/archive').json();self.assertEqual(len(entries),1);self.assertEqual(entries[0]['id'],sid);self.assertEqual(entries[0]['status'],'STOPPED');self.assertGreater(entries[0]['fills'],0)
        detail=self.c.get('/api/archive/'+sid).json();self.assertTrue(detail['archive_only']);self.assertFalse(detail['active'])
        rows=list(csv.DictReader(io.StringIO(self.c.get('/api/archive/'+sid+'/trades.csv').text)));self.assertEqual(len(rows),entries[0]['fills'])
        report=self.c.get('/api/archive/'+sid+'/report.json').json();self.assertEqual(report['session_id'],sid);self.assertTrue(report['archive_only']);self.assertFalse(report['real_orders_enabled'])
        self.c.post('/api/stream/start',json={'mode':'demo'});self.assertEqual(len(self.c.get('/api/archive').json()),2)
    def test_restart_does_not_resume(self):
        sid=self.c.post('/api/stream/start',json={}).json()['session_id'];server.STREAM.stop();server.STREAM=StreamController()
        self.assertFalse(self.c.get('/api/stream').json()['active']);self.assertEqual(self.c.get('/api/archive').json()[0]['status'],'INTERRUPTED')
        self.assertEqual(self.c.get('/api/archive/'+sid).status_code,200)
    def test_diagnostics_does_not_leak_token(self):
        with patch.dict(os.environ,{'UPSTOX_ACCESS_TOKEN':'private-test-token','UPSTOX_INSTRUMENT_KEYS':'NSE_EQ|INE848E01016'}):
            r=self.c.get('/api/diagnostics');d=r.json();self.assertEqual(d['version'],'3.1.0');self.assertTrue(d['token_configured']);self.assertTrue(d['valid_instrument_configuration']);self.assertNotIn('private-test-token',r.text);self.assertFalse(d['real_orders_enabled'])
        self.assertEqual(self.c.get('/api/archive/not-an-id').status_code,404)
    def test_workspace_available(self):
        page=self.c.get('/advanced').text
        for item in ('id="scanner"','id="health"','id="history"','id="mlViz"','V3'):
            self.assertIn(item,page)
        self.assertEqual(self.c.get('/advanced.js').status_code,200)
