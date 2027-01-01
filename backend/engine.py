"""Long-only research simulator. Signal on close, market fill at next open."""
from dataclasses import dataclass, asdict
from datetime import date, timedelta, datetime
import math, random, csv, io

@dataclass(frozen=True)
class Config:
    strategy: str = 'sma'
    fast: int = 10
    slow: int = 30
    capital: float = 100000
    allocation: float = 25
    risk: float = 1
    stop: float = 3
    target: float = 7
    max_drawdown: float = 10
    fee_bps: float = 10
    slip_bps: float = 5
    def __post_init__(self):
        if self.strategy not in ('sma','ema','rsi','breakout','macd','bollinger'): raise ValueError('Invalid strategy')
        if not (2 <= self.fast < self.slow <= 100): raise ValueError('Require 2 <= fast < slow <= 100')
        limits={'capital':(1000,100000000),'allocation':(1,100),'risk':(.1,5),'stop':(.5,30),'target':(.5,100),'max_drawdown':(1,50),'fee_bps':(0,200),'slip_bps':(0,200)}
        for k,(lo,hi) in limits.items():
            v=getattr(self,k)
            if not math.isfinite(v) or not lo<=v<=hi: raise ValueError(f'{k} must be {lo} to {hi}')

def synthetic(symbol='SIM-ALPHA', count=520):
    seed,price={'SIM-ALPHA':(17,1000),'SIM-BETA':(37,250),'SIM-GAMMA':(53,520)}[symbol]
    rng=random.Random(seed); rows=[]; day=date(2024,1,1)
    while len(rows)<count:
        if day.weekday()<5:
            i=len(rows); drift=[.0018,-.0016,.0005,.002,-.0008][(i//55)%5]
            o=price*math.exp(rng.gauss(0,.003)); c=o*math.exp(drift+rng.gauss(0,.012)); h=max(o,c)*(1+rng.uniform(.001,.012)); l=min(o,c)*(1-rng.uniform(.001,.012))
            rows.append(dict(time=day.isoformat(),open=round(o,2),high=round(h,2),low=round(l,2),close=round(c,2),volume=rng.randint(50000,900000))); price=c
        day+=timedelta(days=1)
    return rows

def validate_rows(rows):
    if not 105<=len(rows)<=5000: raise ValueError('Dataset must contain 105 to 5000 daily candles')
    out=[]
    for r in rows:
        try:
            t=str(r['time']); d=date.fromisoformat(t[:10]); vals={k:float(r[k]) for k in ('open','high','low','close','volume')}
            if any(not math.isfinite(v) for v in vals.values()) or min(vals[k] for k in ('open','high','low','close'))<=0 or vals['volume']<0 or vals['low']>min(vals['open'],vals['close']) or vals['high']<max(vals['open'],vals['close']): raise ValueError
        except (ValueError, KeyError, TypeError, OverflowError): raise ValueError('Invalid OHLCV row; check date, prices and volume') from None
        out.append(dict(time=d.isoformat(),**vals))
    out.sort(key=lambda r:r['time'])
    if len({r['time'] for r in out})!=len(out): raise ValueError('Duplicate daily dates are not allowed')
    return out

def parse_csv(text):
    reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if not reader.fieldnames: raise ValueError('CSV needs date,open,high,low,close,volume columns')
    rows=[]
    for raw in reader:
        r={str(k).strip().lower():v for k,v in raw.items()}; r['time']=r.get('time') or r.get('date') or r.get('timestamp'); rows.append(r)
        if len(rows)>5000: raise ValueError('Maximum 5000 candles')
    return validate_rows(rows)

def indicators(rows, cfg):
    closes=[r['close'] for r in rows]; n=len(rows); fast=[]; slow=[]; rsis=[]; ef=es=None
    for i,c in enumerate(closes):
        ef=c if ef is None else ef+(c-ef)*2/(cfg.fast+1); es=c if es is None else es+(c-es)*2/(cfg.slow+1)
        fast.append((ef if cfg.strategy=='ema' else sum(closes[i-cfg.fast+1:i+1])/cfg.fast) if i+1>=cfg.fast else None)
        slow.append((es if cfg.strategy=='ema' else sum(closes[i-cfg.slow+1:i+1])/cfg.slow) if i+1>=cfg.slow else None)
        if i<14: rsis.append(None)
        else:
            changes=[closes[j]-closes[j-1] for j in range(i-13,i+1)]; gain=sum(max(x,0) for x in changes); loss=sum(max(-x,0) for x in changes)
            rsis.append(50 if gain==loss==0 else 100 if loss==0 else 100-100/(1+gain/loss))
    return fast,slow,rsis

def signal(rows,i,cfg,ind):
    f,s,r=ind
    if i<cfg.slow: return 'HOLD'
    if cfg.strategy in ('sma','ema'): return 'BUY' if f[i]>s[i] else 'SELL' if f[i]<s[i] else 'HOLD'
    if cfg.strategy=='rsi' and r[i] is None: return 'HOLD'
    if cfg.strategy=='rsi': return 'BUY' if r[i]<30 else 'SELL' if r[i]>65 else 'HOLD'
    c=rows[i]['close']; previous=rows[i-cfg.slow:i]
    if cfg.strategy=='bollinger':
        mean=s[i]; vals=[x['close'] for x in rows[i-cfg.slow+1:i+1]]; sd=math.sqrt(sum((x-mean)**2 for x in vals)/len(vals))
        return 'BUY' if c<mean-2*sd else 'SELL' if c>=mean else 'HOLD'
    if cfg.strategy=='macd':
        # Fast/slow EMA difference relative to its 9-bar EMA, using current/past data only.
        a=b=rows[0]['close']; sig=0.
        for bar in rows[:i+1]:
            a+=(bar['close']-a)*2/(cfg.fast+1); b+=(bar['close']-b)*2/(cfg.slow+1); m=a-b; sig+=(m-sig)*.2
        return 'BUY' if m>sig else 'SELL' if m<sig else 'HOLD'
    return 'BUY' if c>max(x['high'] for x in previous) else 'SELL' if c<min(x['low'] for x in previous[-cfg.fast:]) else 'HOLD'

def initial(cfg):
    return dict(cash=cfg.capital,qty=0,entry=0.0,entry_cost=0.0,pending=None,peak=cfg.capital,drawdown=0.0,max_dd=0.0,halted=False,realized=0.0,fees=0.0,orders=[],equity=[],signal='HOLD',last_event='Ready',wins=0,losses=0,closed=0,gross_win=0.0,gross_loss=0.0)

def trade(state, side, bar, cfg, reason):
    slip=cfg.slip_bps/10000; fee=cfg.fee_bps/10000; p=bar['open']*(1+slip if side=='BUY' else 1-slip)
    if side=='BUY':
        if state['qty'] or state['halted']: return
        budget=min(state['cash'],state['cash']*cfg.allocation/100)
        q=min(int(budget/(p*(1+fee))),int(state['cash']*cfg.risk/100/(p*cfg.stop/100)))
        if q<=0: state['last_event']='Risk sizing rejected buy'; return
        charge=q*p*fee; cost=q*p+charge; state['cash']-=cost; state['qty']=q; state['entry']=p; state['entry_cost']=cost; pnl=None
    else:
        q=state['qty']
        if not q:return
        charge=q*p*fee; proceeds=q*p-charge; pnl=proceeds-state['entry_cost']; state['cash']+=proceeds; state['realized']+=pnl; state['closed']+=1
        state['wins']+=int(pnl>0); state['losses']+=int(pnl<0); state['gross_win']+=max(pnl,0); state['gross_loss']+=max(-pnl,0); state['qty']=0; state['entry']=0.; state['entry_cost']=0.
    state['fees']+=charge; state['orders'].append(dict(time=bar['time'],side=side,qty=q,price=p,fee=charge,pnl=pnl,reason=reason)); state['last_event']=f'{side} {q} / {reason}'

def advance(state,rows,i,cfg,ind):
    b=rows[i]; pending=state['pending']; state['pending']=None
    if pending: trade(state,pending['side'],b,cfg,pending['reason'])
    eq=state['cash']+state['qty']*b['close']; state['peak']=max(state['peak'],eq); state['drawdown']=100*(state['peak']-eq)/state['peak']; state['max_dd']=max(state['max_dd'],state['drawdown'])
    sig=signal(rows,i,cfg,ind); state['signal']=sig
    if state['drawdown']>=cfg.max_drawdown: state['halted']=True
    if state['qty']:
        change=(b['close']/state['entry']-1)*100
        reason='Drawdown kill switch' if state['halted'] else 'Close-based stop' if change<=-cfg.stop else 'Close-based target' if change>=cfg.target else 'Strategy exit' if sig=='SELL' else None
        if reason:state['pending']=dict(side='SELL',reason=reason)
    elif not state['halted'] and sig=='BUY': state['pending']=dict(side='BUY',reason='Strategy entry')
    state['equity'].append(dict(time=b['time'],value=eq,drawdown=state['drawdown']))
    return state

def metrics(state,cfg,rows,start,end):
    equity=state['equity'][-1]['value'] if state['equity'] else cfg.capital
    bench=100*(rows[end]['close']/rows[start]['open']-1) if end>=start else 0
    values=[cfg.capital]+[r['value'] for r in state['equity']]; returns=[b/a-1 for a,b in zip(values,values[1:]) if a>0]
    mean=sum(returns)/len(returns) if returns else 0; sd=math.sqrt(sum((x-mean)**2 for x in returns)/(len(returns)-1)) if len(returns)>1 else 0
    return dict(equity=equity,net=equity-cfg.capital,return_pct=100*(equity/cfg.capital-1),benchmark_pct=bench,max_drawdown=state['max_dd'],drawdown=state['drawdown'],win_rate=100*state['wins']/state['closed'] if state['closed'] else None,closed=state['closed'],wins=state['wins'],losses=state['losses'],profit_factor=state['gross_win']/state['gross_loss'] if state['gross_loss'] else None,sharpe=mean/sd*math.sqrt(252) if sd else None,fees=state['fees'],realized=state['realized'],unrealized=state['qty']*rows[end]['close']-state['entry_cost'] if state['qty'] else 0,exposure=100*state['qty']*rows[end]['close']/equity if equity else 0)

def run(rows,cfg,start,end):
    state=initial(cfg); ind=indicators(rows,cfg)
    for i in range(start,end+1): advance(state,rows,i,cfg,ind)
    return state,metrics(state,cfg,rows,start,end),ind
