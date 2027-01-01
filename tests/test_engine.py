import unittest
from backend.engine import *

class EngineTests(unittest.TestCase):
    def test_next_open_no_lookahead(self):
        rows=[dict(time=str(i),open=100+i,close=101+i,high=102+i,low=99+i,volume=100) for i in range(12)]
        cfg=Config(fast=2,slow=3,fee_bps=0,slip_bps=0)
        s=initial(cfg);ind=indicators(rows,cfg)
        advance(s,rows,3,cfg,ind);self.assertEqual(s['qty'],0);self.assertEqual(s['pending']['side'],'BUY')
        advance(s,rows,4,cfg,ind);self.assertEqual(s['orders'][0]['price'],rows[4]['open']);self.assertEqual(s['orders'][0]['time'],'4')
    def test_causal_indicators(self):
        rows=synthetic();cfg=Config(strategy='ema');a=indicators(rows,cfg);b=indicators(rows[:200],cfg)
        for i in range(3):self.assertEqual(a[i][:200],b[i])
    def test_accounting(self):
        rows=synthetic();cfg=Config();s,m,_=run(rows,cfg,100,519)
        self.assertAlmostEqual(m['net'],m['realized']+m['unrealized'],places=7);self.assertGreaterEqual(s['cash'],0);self.assertGreaterEqual(m['fees'],0)
        self.assertEqual(s['closed'],sum(o['side']=='SELL' for o in s['orders']))
    def test_four_strategies(self):
        for strategy in ('sma','ema','rsi','breakout'):
            cfg=Config(strategy=strategy);s,m,_=run(synthetic(),cfg,100,519)
            self.assertEqual(len(s['equity']),420);self.assertTrue(math.isfinite(m['net']))
    def test_kill_switch(self):
        cfg=Config(fast=2,slow=3,max_drawdown=1,allocation=100,risk=5,stop=1,fee_bps=0,slip_bps=0)
        rows=[dict(time=str(i),open=100+i,close=101+i,high=102+i,low=99+i,volume=100) for i in range(8)]
        rows[4]['close']=30;rows[4]['low']=29
        s=initial(cfg);ind=indicators(rows,cfg);advance(s,rows,3,cfg,ind);advance(s,rows,4,cfg,ind)
        self.assertTrue(s['halted']);self.assertEqual(s['pending']['side'],'SELL');advance(s,rows,5,cfg,ind);self.assertEqual(s['qty'],0);self.assertIsNone(s['pending'])
    def test_validation(self):
        with self.assertRaises(ValueError):Config(fast=30,slow=10)
        with self.assertRaises(ValueError):validate_rows([synthetic()[0]]*105)
        rows=synthetic();rows[0]['high']=0
        with self.assertRaises(ValueError):validate_rows(rows)
    def test_csv(self):
        out=io.StringIO();w=csv.DictWriter(out,fieldnames=['time','open','high','low','close','volume']);w.writeheader();w.writerows(synthetic());self.assertEqual(len(parse_csv(out.getvalue())),520)

if __name__=='__main__':unittest.main()
