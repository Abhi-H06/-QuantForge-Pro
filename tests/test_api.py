import unittest,tempfile,os,csv,io
from pathlib import Path
from unittest.mock import patch,Mock
from fastapi.testclient import TestClient
import server
from backend.engine import synthetic
class APITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.original=server.DB;server.DB=Path(self.temp.name)/'test.db';self.client=TestClient(server.app);self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None);server.DB=self.original;self.temp.cleanup()
    def test_replay_and_persistence(self):
        self.assertEqual(self.client.get('/api/paper').json()['index'],100)
        r=self.client.post('/api/paper/control',json={'action':'step'});self.assertEqual(r.status_code,200);self.assertEqual(r.json()['index'],101)
        self.assertEqual(server.load_session()['index'],101)
        r=self.client.post('/api/paper/control',json={'action':'kill'}).json();self.assertTrue(r['state']['halted']);self.assertFalse(r['running'])
        self.assertIn('text/csv',self.client.get('/api/paper/export').headers['content-type'])
    def test_heldout_and_validation(self):
        r=self.client.post('/api/backtest',json={});self.assertEqual(r.status_code,200);d=r.json();self.assertEqual(d['segment'],'test');self.assertEqual(len(d['equity']),156)
        self.assertEqual(self.client.post('/api/backtest',json={'fast':30,'slow':10}).status_code,400)
    def test_csv_import(self):
        o=io.StringIO();w=csv.DictWriter(o,fieldnames=['time','open','high','low','close','volume']);w.writeheader();w.writerows(synthetic())
        r=self.client.post('/api/import/csv',json={'name':'sample','csv_text':o.getvalue()});self.assertEqual(r.status_code,200);self.assertEqual(self.client.post('/api/backtest',json={'dataset':r.json()['id']}).status_code,200)
    def test_websocket(self):
        with self.client.websocket_connect('/ws/paper') as ws:self.assertEqual(ws.receive_json()['source'],'SYNTHETIC REPLAY')
    @patch.dict(os.environ,{'UPSTOX_ACCESS_TOKEN':'mock','UPSTOX_INSTRUMENT_KEYS':'NSE_EQ|INE848E01016'})
    @patch('requests.get')
    def test_provider_mock(self,get):
        r=Mock(status_code=200);r.json.return_value={'status':'success','data':{'NSE_EQ:NHPC':{'last_price':100}}};get.return_value=r
        self.assertEqual(self.client.get('/api/quotes').json()['quotes'][0]['last_price'],100)
        r.json.return_value={'status':'success','data':{'candles':[[x['time'],x['open'],x['high'],x['low'],x['close'],x['volume'],0] for x in synthetic()]}}
        d=self.client.post('/api/import/upstox',json={'instrument_key':'NSE_EQ|INE848E01016','start':'2024-01-01','end':'2025-12-31'});self.assertEqual(d.status_code,200);self.assertEqual(d.json()['count'],520)
    def test_no_real_orders(self):
        self.assertFalse(self.client.get('/api/health').json()['real_orders_enabled']);self.assertEqual(self.client.post('/api/orders',json={}).status_code,404)
