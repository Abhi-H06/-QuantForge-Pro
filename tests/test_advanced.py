import unittest, tempfile
from pathlib import Path
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
from backend.engine import Config, synthetic, run
from backend.stream import StreamBook
from backend.research import strategy_scan, intelligence, portfolio, sentiment
import server

class AdvancedTests(unittest.TestCase):
    def test_six_strategies(self):
        rows=synthetic(); out=strategy_scan(rows,Config()); self.assertEqual(len(out['comparison']),6);self.assertGreaterEqual(len(out['folds']),4)
        for strategy in ('macd','bollinger'):
            cfg=Config(strategy=strategy);st,m,_=run(rows,cfg,30,len(rows)-1);self.assertGreaterEqual(st['cash'],0);self.assertGreater(m['equity'],0)
    def test_ml_and_portfolio(self):
        a=synthetic();b=synthetic('SIM-BETA'); m=intelligence(a);self.assertTrue(0<=m['accuracy']<=100);self.assertEqual(sum(sum(r) for r in m['confusion']),m['test']);p=portfolio({'a':a,'b':b});self.assertEqual(p['common_dates'],520);self.assertAlmostEqual(p['correlation'][0][0],1);self.assertEqual(p['shock_one_pct'],-5)
    def test_sentiment(self):
        self.assertEqual(sentiment('profit growth')['label'],'POSITIVE');self.assertEqual(sentiment('fraud loss')['label'],'NEGATIVE');self.assertEqual(sentiment('the company')['score'],0)
    def test_demo_accounting_and_kill(self):
        b=StreamBook(cfg=Config(fast=3,slow=8,capital=35000));
        for _ in range(45):b.demo_step()
        self.assertGreater(len(b.orders),0);self.assertGreaterEqual(b.cash,0);self.assertAlmostEqual(b.equity(),b.cash+sum(x['qty']*x['price'] for x in b.items.values()))
        b.kill();b.demo_step();self.assertTrue(b.halted);self.assertTrue(all(x['qty']==0 for x in b.items.values()));n=len(b.orders)
        for _ in range(20):b.demo_step()
        self.assertEqual(n,len(b.orders))
    def test_small_capital_reports_rejection(self):
        b=StreamBook(cfg=Config(fast=5,slow=15,capital=1000,allocation=25))
        for _ in range(18):b.demo_step()
        self.assertEqual(len(b.orders),0)
        self.assertEqual(b.cash,1000)
        self.assertTrue(all('Per-symbol allocation' in x['entry_status'] for x in b.snapshot()['items']))
        larger=StreamBook(cfg=Config(fast=5,slow=15,capital=10000,allocation=25))
        for _ in range(18):larger.demo_step()
        self.assertGreater(len(larger.orders),0)
        self.assertGreaterEqual(larger.cash,0)
    def test_rsi_short_slow_period(self):
        cfg=Config(strategy='rsi',fast=3,slow=8)
        st,metrics,_=run(synthetic(),cfg,9,519)
        self.assertGreater(metrics['equity'],0)
        b=StreamBook(cfg=cfg)
        for _ in range(20):b.demo_step()
        self.assertEqual(len(b.items['SIM-ALPHA']['bars']),19)
    def test_live_stale_duplicate_and_market_gate(self):
        key='NSE_EQ|INE848E01016';b=StreamBook('live',[key],Config(fast=2,slow=3));ts=datetime(2026,12,30,10,0,tzinfo=timezone(timedelta(hours=5,minutes=30))).timestamp();b.connection='CONNECTED'
        b.message({'type':'market_info','marketInfo':{'segmentStatus':{'NSE_EQ':'NORMAL_OPEN'}}},ts)
        self.assertFalse(b.ingest(key,100,ts,ts+31));self.assertIsNone(b.items[key]['bar']);self.assertFalse(b.ingest(key,100,ts,ts))
        self.assertTrue(b.ingest(key,101,ts+60,ts+60));self.assertFalse(b.ingest(key,102,ts+60,ts+60));
        b.message({'type':'market_info','marketInfo':{'segmentStatus':{'NSE_EQ':'NORMAL_CLOSE'}}},ts+120);self.assertFalse(b.ingest(key,103,ts+120,ts+120));b.disconnect();self.assertEqual(len(b.items[key]['bars']),0)
    def test_live_parser_warmup_and_no_lookahead(self):
        key='NSE_EQ|INE848E01016';b=StreamBook('live',[key],Config(fast=2,slow=3));ts=datetime(2026,12,30,10,0,tzinfo=timezone(timedelta(hours=5,minutes=30))).timestamp();b.connection='CONNECTED';b.market='NORMAL_OPEN'
        for i in range(4):
            t=ts+i*60;b.message({'feeds':{key:{'ltpc':{'ltp':100+i,'ltt':str(int(t*1000))}}}},t)
        self.assertEqual(len(b.orders),0)
        t=ts+4*60;b.message({'feeds':{key:{'ltpc':{'ltp':104,'ltt':str(int(t*1000))}}}},t);self.assertEqual(b.orders[0]['side'],'BUY');self.assertAlmostEqual(b.orders[0]['price'],104*1.0005)
        b.kill();b.ingest(key,103,t+1,t+1);self.assertEqual(b.items[key]['qty'],0)
    def test_api(self):
        with tempfile.TemporaryDirectory() as td:
            original=server.DB;server.DB=Path(td)/'test.db'
            try:
                with TestClient(server.app) as c:
                    self.assertEqual(c.get('/advanced').status_code,200)
                    self.assertEqual(c.post('/api/research/strategies',json={}).status_code,200)
                    self.assertEqual(c.post('/api/research/ml',json={}).status_code,200)
                    self.assertEqual(c.post('/api/research/portfolio',json={'datasets':['SIM-ALPHA','SIM-BETA']}).status_code,200)
                    self.assertEqual(c.post('/api/research/sentiment',json={'text':'profit'}).json()['label'],'POSITIVE')
                    self.assertEqual(c.post('/api/stream/start',json={'mode':'demo'}).status_code,200)
                    self.assertEqual(c.post('/api/stream/start',json={'mode':'demo'}).status_code,400)
                    self.assertFalse(c.get('/api/stream').json()['real_orders_enabled'])
                    self.assertTrue(c.post('/api/stream/kill',json={}).json()['halted'])
                    self.assertFalse(c.post('/api/stream/stop',json={}).json()['active'])
                    self.assertEqual(c.post('/api/stream/start',json={},headers={'origin':'https://evil.example'}).status_code,403)
            finally:server.DB=original
if __name__=='__main__':unittest.main()
