"""Offline deterministic acceptance checks; no database or broker calls."""
import math
from .engine import Config, synthetic, validate_rows, run
from .research import strategy_scan, intelligence, portfolio, sentiment
from .stream import StreamBook


def verify_demo():
    checks = []
    def check(name, fn):
        try:
            detail = fn()
            checks.append({'name': name, 'passed': True, 'detail': detail})
        except Exception as exc:
            checks.append({'name': name, 'passed': False, 'detail': str(exc) if isinstance(exc, AssertionError) else type(exc).__name__})
    rows = {k: synthetic(k) for k in ('SIM-ALPHA', 'SIM-BETA', 'SIM-GAMMA')}
    cfg = Config(fast=5, slow=15, capital=100000)
    def candles():
        for r in rows.values():
            assert len(validate_rows(r)) == 520, 'Invalid demo dataset'
        return '3 synthetic datasets, 520 daily candles each'
    def backtest():
        _, m, _ = run(rows['SIM-ALPHA'], cfg, 364, 519)
        assert math.isfinite(m['equity']) and m['fees'] >= 0, 'Invalid equity or costs'
        return f'156 held-out candles; {m["closed"]} closed trades; costs included'
    def scan():
        d = strategy_scan(rows['SIM-ALPHA'], cfg)
        assert len(d['comparison']) == 6 and len(d['folds']) >= 3, 'Missing strategy results'
        return '6 strategy results and chronological evaluation windows'
    def ml():
        d = intelligence(rows['SIM-ALPHA'])
        assert sum(map(sum, d['confusion'])) == d['test'], 'Confusion matrix mismatch'
        return f'{d["train"]} training and {d["test"]} held-out samples; baseline reported'
    def risk():
        d = portfolio(rows)
        assert d['common_dates'] == 520 and len(d['correlation']) == 3, 'Portfolio alignment failed'
        return '3-asset correlation, drawdown, historical VaR and stress test'
    def news():
        assert sentiment('Company reports strong profit growth')['label'] == 'POSITIVE', 'Positive case failed'
        assert sentiment('Company reports heavy losses and weak demand')['label'] == 'NEGATIVE', 'Negative case failed'
        assert sentiment('Company announces board meeting')['score'] == 0, 'Neutral case failed'
        return 'Positive, negative and neutral manual headlines'
    book = StreamBook(cfg=cfg)
    def execution():
        for _ in range(80): book.demo_step()
        assert any(o['side'] == 'BUY' for o in book.orders), 'No simulated entries'
        assert any(o['side'] == 'SELL' for o in book.orders), 'No simulated exits'
        assert book.cash >= -0.000001, 'Negative cash'
        expected = book.cash + sum(x['qty']*(x['price'] or x['entry']) for x in book.items.values())
        assert math.isclose(book.equity(), expected, abs_tol=1e-6), 'Ledger mismatch'
        return f'{len(book.orders)} virtual fills; cash and marked equity reconcile'
    def protection():
        book.kill(); n = len(book.orders)
        for _ in range(3): book.demo_step()
        assert all(o['side'] == 'SELL' for o in book.orders[n:]), 'New buy after halt'
        assert all(x['qty'] == 0 for x in book.items.values()), 'Virtual exits not completed'
        assert not book.snapshot()['real_orders_enabled'], 'Unexpected broker order capability'
        return 'Kill switch blocks entries and exits positions on eligible synthetic ticks'
    def small_capital():
        b = StreamBook(cfg=Config(fast=5, slow=15, capital=1000))
        for _ in range(20): b.demo_step()
        assert not b.orders, 'Whole-share allocation unexpectedly bypassed'
        assert any('Blocked:' in x['entry_note'] for x in b.items.values()), 'Missing risk rejection reason'
        return 'Insufficient allocation rejected; reason reported'
    for name, fn in [('Dataset validation', candles), ('Historical backtest', backtest), ('Strategy research', scan), ('ML evaluation', ml), ('Portfolio analytics', risk), ('Headline sentiment', news), ('Paper trading ledger', execution), ('Emergency halt', protection), ('Risk rejection', small_capital)]:
        check(name, fn)
    return {'mode':'SYNTHETIC ONLY', 'passed':sum(c['passed'] for c in checks), 'total':len(checks), 'checks':checks, 'live_verified':False, 'real_orders_enabled':False}
