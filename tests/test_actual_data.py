import io, json, gzip, os, tempfile, time, threading, unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, Mock
from fastapi.testclient import TestClient
from backend import provider
from backend.feed_protocol import FeedResponse, decode_frame, subscription
from backend.stream import StreamBook, StreamController
from backend.engine import Config, synthetic
from backend.market import MarketError
from websockets.sync.server import serve
import server

NSE='NSE_EQ|INE848E01016'; BSE='BSE_EQ|INE848E01016'
ROW={'segment':'NSE_EQ','instrument_key':NSE,'trading_symbol':'NHPC','name':'NHPC LIMITED','instrument_type':'EQ','lot_size':1}

def market_frame(nse=2,bse=3):
    r=FeedResponse(type=2);r.marketInfo.segmentStatus['NSE_EQ']=nse;r.marketInfo.segmentStatus['BSE_EQ']=bse;return r.SerializeToString()

def tick_frame(key,ts,price=77.14):
    r=FeedResponse(type=1);r.feeds[key].ltpc.ltp=price;r.feeds[key].ltpc.ltt=int(ts*1000);return r.SerializeToString()

class ActualDataTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=server.DB;self.stream=server.STREAM;self.cache=provider.CACHE
        server.DB=Path(self.tmp.name)/'local.db';server.STREAM=StreamController();provider.CACHE=Path(self.tmp.name)/'private'/'catalogue.json'
        self.client=TestClient(server.app);self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None);server.DB=self.db;server.STREAM=self.stream;provider.CACHE=self.cache;self.tmp.cleanup()
    def test_catalogue_search_and_cache(self):
        bse={**ROW,'segment':'BSE_EQ','instrument_key':BSE}
        with patch.object(provider,'download_master',side_effect=lambda x: provider.parse_master([ROW] if x=='NSE' else [bse],x)) as dl:
            d=self.client.get('/api/catalogue?q=nhpc').json();self.assertEqual(d['total'],2);self.assertEqual(d['catalogue_count'],2);self.assertFalse(d['stale']);self.assertEqual(dl.call_count,2)
            d=self.client.get('/api/catalogue?q=INE848E01016&exchange=BSE').json();self.assertEqual(d['items'][0]['key'],BSE);self.assertEqual(dl.call_count,2)
        with patch.object(provider,'download_master',side_effect=MarketError('Offline')):
            d=self.client.get('/api/catalogue?refresh=true').json();self.assertTrue(d['stale']);self.assertEqual(d['total'],2)
    def test_catalogue_failure_no_fake(self):
        with patch.object(provider,'download_master',side_effect=MarketError('Provider offline')):
            r=self.client.get('/api/catalogue');self.assertEqual(r.status_code,503);self.assertNotIn('SIM-ALPHA',r.text)
    def test_master_filters_out_derivatives(self):
        rows=provider.parse_master([ROW,{**ROW,'instrument_key':'NSE_FO|123','segment':'NSE_FO'}],'NSE')
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['key'],NSE)
    def test_stock_news_provider_and_empty(self):
        data={'status':'success','data':{NSE:[{'heading':'Strong profit growth','summary':'Company reports gains','article_link':'https://upstox.com/news/example/','published_time':1798780000000}],BSE:[]},'metadata':{'page':{'total_pages':2}}}
        with patch.object(provider,'provider_get',return_value=data) as call:
            r=self.client.post('/api/market/news',json={'instruments':[NSE],'page':1});self.assertEqual(r.status_code,200);d=r.json();self.assertEqual(d['source'],'UPSTOX NEWS');self.assertEqual(d['articles'][0]['sentiment']['label'],'POSITIVE');self.assertEqual(d['page']['total_pages'],2)
            self.assertEqual(call.call_args.args[0],'/v2/news');self.assertEqual(call.call_args.args[1]['instrument_keys'],NSE)
        with patch.object(provider,'provider_get',return_value={'status':'success','data':{NSE:[]}}):
            self.assertEqual(self.client.post('/api/market/news',json={'instruments':[NSE]}).json()['articles'],[])
        self.assertEqual(self.client.post('/api/market/news',json={'instruments':['SIM-ALPHA']}).status_code,400)
    def test_news_dedup_and_invalid_link(self):
        article={'heading':'Company update','article_link':'javascript:alert(1)','published_time':1798780000000}
        with patch.object(provider,'provider_get',return_value={'data':{NSE:[article],BSE:[article]}}):
            a=provider.news([NSE,BSE])['articles'];self.assertEqual(len(a),1);self.assertEqual(a[0]['url'],'');self.assertEqual(set(a[0]['instruments']),{NSE,BSE})
    def test_authorization_does_not_leak_url(self):
        url='wss://xyz.upstox.com/feeds?code=secret-one-time-code'
        with patch.object(provider,'provider_get',return_value={'data':{'authorized_redirect_uri':url}}):
            self.assertEqual(provider.authorize_socket(),url)
            r=self.client.post('/api/market/probe-feed',json={});self.assertEqual(r.status_code,200);self.assertNotIn('secret-one-time-code',r.text)
        with patch.object(provider,'provider_get',return_value={'data':{'authorized_redirect_uri':'wss://evil.example/secret'}}):
            with self.assertRaises(MarketError):provider.authorize_socket()
    def test_selected_quotes_no_demo(self):
        mock=Mock(status_code=200);mock.json.return_value={'status':'success','data':{'NSE_EQ:NHPC':{'last_price':77.14,'instrument_token':NSE,'cp':76.0,'volume':111}}}
        with patch.dict(os.environ,{'UPSTOX_ACCESS_TOKEN':'private-fixture'}),patch('requests.get',return_value=mock) as get:
            r=self.client.post('/api/market/quotes',json={'instruments':[NSE]});self.assertEqual(r.status_code,200);self.assertEqual(r.json()['quotes'][0]['instrument_key'],NSE);self.assertEqual(get.call_args.kwargs['params']['instrument_key'],NSE)
            mock.status_code=401;r=self.client.post('/api/market/quotes',json={'instruments':[NSE]});self.assertEqual(r.status_code,503);self.assertNotIn('private-fixture',r.text);self.assertNotIn('DEMO',r.text)
    def test_strict_research_rejects_demo(self):
        for endpoint in ('strategies','ml'):
            self.assertEqual(self.client.post('/api/research/'+endpoint,json={'dataset':'SIM-ALPHA','provider_only':True}).status_code,400)
        self.assertEqual(self.client.post('/api/research/portfolio',json={'datasets':['SIM-ALPHA','SIM-BETA'],'provider_only':True}).status_code,400)
        key=server.store_dataset(synthetic(),NSE,'UPSTOX DAILY')['id'] # test fixture only, not a genuine download
        self.assertEqual(self.client.post('/api/research/ml',json={'dataset':key,'provider_only':True}).status_code,200)
    def test_bse_and_nse_gating_binary(self):
        b=StreamBook('live',[NSE,BSE],Config(fast=2,slow=3));b.connection='CONNECTED';ts=datetime(2026,12,30,10,0,tzinfo=timezone(timedelta(hours=5,minutes=30))).timestamp()
        b.message(decode_frame(market_frame()),ts)
        self.assertEqual(b.market,'MIXED');self.assertEqual(b.segment_status(BSE),'NORMAL_CLOSE')
        b.message(decode_frame(tick_frame(NSE,ts)),ts);b.message(decode_frame(tick_frame(BSE,ts)),ts)
        self.assertIsNotNone(b.items[NSE]['bar']);self.assertIsNone(b.items[BSE]['bar']);self.assertEqual(b.items[BSE]['price'],77.14)
        self.assertEqual(b.frames,3);self.assertEqual(len(b.orders),0)
        self.assertEqual(json.loads(subscription([NSE,BSE]))['data']['instrumentKeys'],[NSE,BSE])
    def test_authorization_error_state(self):
        with patch.dict(os.environ,{'UPSTOX_ACCESS_TOKEN':'test'}),patch('backend.stream.authorize_socket',side_effect=MarketError('Upstox HTTP 401. Token invalid.')):
            r=self.client.post('/api/stream/start',json={'mode':'live','instruments':[NSE]});self.assertEqual(r.status_code,200);server.STREAM.thread.join(2)
            s=self.client.get('/api/stream').json();self.assertEqual(s['connection'],'FEED ERROR');self.assertIn('401',s['detail']);self.assertEqual(s['mode'],'live');self.assertEqual(s['orders'],[])
    def test_loopback_binary_transport(self):
        # Real WebSocket transport against a local mock provider. No external credentials.
        received=[];finished=threading.Event()
        def handler(ws):
            received.append(ws.recv(timeout=5));ws.send(market_frame(nse=3));ws.send(tick_frame(NSE,time.time()-3600));finished.wait(6)
        with serve(handler,'127.0.0.1',0) as sock:
            thread=threading.Thread(target=sock.serve_forever,daemon=True);thread.start();port=sock.socket.getsockname()[1]
            try:
                with patch.dict(os.environ,{'UPSTOX_ACCESS_TOKEN':'test'}),patch('backend.stream.authorize_socket',return_value=f'ws://127.0.0.1:{port}'):
                    server.STREAM.start('live',Config(),[NSE]);end=time.monotonic()+5
                    while time.monotonic()<end and server.STREAM.snapshot().get('frames',0)<2:time.sleep(.05)
                    s=server.STREAM.snapshot();self.assertEqual(s['frames'],2);self.assertEqual(s['connection'],'CONNECTED');self.assertEqual(s['market'],'NORMAL_CLOSE');self.assertEqual(s['items'][0]['price'],77.14);self.assertFalse(s['items'][0]['fresh']);self.assertEqual(s['orders'],[]);self.assertIsInstance(received[0],bytes);self.assertEqual(json.loads(received[0])['method'],'sub')
            finally:
                finished.set();server.STREAM.stop();server.STREAM.thread.join(5);sock.shutdown();thread.join(5)
    def test_workspace_defaults(self):
        html=self.client.get('/advanced').text
        for marker in ('id="catalogSearch"','id="fetchNews"','id="probeFeed"','value="live" selected','value="real" selected'):self.assertIn(marker,html)
        self.assertEqual(self.client.get('/',follow_redirects=False).status_code,307)
        self.assertEqual(self.client.get('/demo').status_code,200)

if __name__=='__main__':unittest.main()
