import tempfile, unittest
from pathlib import Path
from fastapi.testclient import TestClient
from backend.stream import StreamController
import server

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.old_db=server.DB; self.old_stream=server.STREAM
        server.DB=Path(self.tmp.name)/'test.db'; server.STREAM=StreamController()
        self.client=TestClient(server.app); self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None); server.DB=self.old_db; server.STREAM=self.old_stream; self.tmp.cleanup()
    def test_verification_isolated(self):
        self.client.post('/api/stream/start',json={'mode':'demo','capital':10000}).raise_for_status()
        before=server.STREAM.book.session_id
        response=self.client.post('/api/verify/demo',json={}); self.assertEqual(response.status_code,200)
        data=response.json(); self.assertEqual(data['passed'],9); self.assertEqual(data['total'],9)
        self.assertFalse(data['live_verified']); self.assertFalse(data['real_orders_enabled'])
        self.assertEqual(server.STREAM.book.session_id,before); self.assertTrue(server.STREAM.book.active)
    def test_unified_workspace(self):
        html=self.client.get('/advanced').text
        for marker in ('id="data"','id="mlData"','id="verifyDemo"','id="importHistory"','id="importLocal"'):
            self.assertIn(marker,html)
        self.assertEqual(self.client.get('/api/diagnostics').json()['version'],'3.2.0')
    def test_import_research_pipeline(self):
        sample=(Path(server.ROOT)/'examples'/'synthetic_daily.csv').read_text()
        d=self.client.post('/api/import/csv',json={'name':'Acceptance synthetic CSV','csv_text':sample}).json()
        self.assertGreaterEqual(d['count'],105)
        key=d['id']; self.assertIn(key,[x['id'] for x in self.client.get('/api/datasets').json()])
        self.assertEqual(len(self.client.post('/api/research/strategies',json={'dataset':key}).json()['comparison']),6)
        self.assertGreater(self.client.post('/api/research/ml',json={'dataset':key}).json()['test'],0)
