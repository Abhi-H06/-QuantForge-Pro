"""Private, long-only paper execution from tick-derived minute bars. Never sends orders."""
import os, time, json, math, random, threading, copy, re, uuid
from datetime import datetime, timezone, timedelta
from .engine import Config, indicators, signal

class StreamBook:
    def __init__(self, mode='demo', keys=None, cfg=None):
        self.session_id=uuid.uuid4().hex; self.started_at=datetime.now(timezone.utc).isoformat(); self.mode=mode; self.cfg=cfg or Config(fast=5,slow=15); self.keys=keys or ['SIM-ALPHA','SIM-BETA','SIM-GAMMA']; self.cash=self.cfg.capital; self.peak=self.cash; self.max_dd=0.; self.halted=False; self.active=True; self.market='DEMO' if mode=='demo' else 'UNKNOWN'; self.connection='DEMO' if mode=='demo' else 'CONNECTING'; self.orders=[]; self.fees=0.; self.realized=0.; self.equity_history=[]; self.items={k:dict(price=None,ts=0,bar=None,bars=[],qty=0,entry=0.,cost=0.,signal='WARMUP',pending=None,entry_note='Collecting closed bars') for k in self.keys}; self.rng=random.Random(83); self.demo_n=0
    def equity(self): return self.cash+sum(x['qty']*(x['price'] or x['entry']) for x in self.items.values())
    def buy_capacity(self, price):
        """Integer shares only: report the binding constraint without relaxing it."""
        c=self.cfg; eq=self.equity(); p=price*(1+c.slip_bps/10000); unit=p*(1+c.fee_bps/10000)
        exposure=sum(v['qty']*(v['price'] or v['entry']) for v in self.items.values())
        limits={
            'Available cash': (self.cash, unit),
            'Per-symbol allocation': (eq*c.allocation/100, unit),
            'Portfolio exposure cap': (max(0,eq*.8-exposure), unit),
            'Stop-risk budget': (eq*c.risk/100, p*c.stop/100),
        }
        qty=min(int(max(0,budget)/cost) for budget,cost in limits.values())
        if qty<=0:
            name,(budget,cost)=min(limits.items(),key=lambda item:item[1][0]/item[1][1])
            return 0,f'Blocked: {name} (Rs {budget:,.2f} available; Rs {cost:,.2f} needed for 1 share)'
        return qty,f'Eligible: up to {qty} whole share(s)'
    def fill(self,k,side,price,ts,reason):
        x=self.items[k]; c=self.cfg; fee=c.fee_bps/10000; p=price*(1+c.slip_bps/10000 if side=='BUY' else 1-c.slip_bps/10000); eq=self.equity()
        if side=='BUY':
            if self.halted or x['qty']:return
            q,note=self.buy_capacity(price); x['entry_note']=note
            if q<=0:return
            x['entry_note']=f'BUY filled: {q} share(s)'
            charge=p*q*fee; x['qty']=q; x['entry']=p; x['cost']=p*q+charge; self.cash-=x['cost']; pnl=None
        else:
            q=x['qty'];
            if not q:return
            charge=p*q*fee; proceeds=p*q-charge; pnl=proceeds-x['cost']; self.realized+=pnl; self.cash+=proceeds; x.update(qty=0,entry=0.,cost=0.,entry_note=f'SELL filled: {q} share(s)')
        self.fees+=charge; self.orders.append(dict(time=datetime.fromtimestamp(ts,timezone.utc).isoformat(),instrument=k,side=side,qty=q,price=p,fee=charge,pnl=pnl,reason=reason)); self.orders=self.orders[-2000:]
    def kill(self):
        self.halted=True
        for x in self.items.values():x['pending']=None
    def disconnect(self):
        self.connection='DISCONNECTED'; self.market='UNKNOWN'
        for x in self.items.values():x['bar']=None;x['bars']=[];x['pending']=None;x['signal']='WARMUP';x['entry_note']='Collecting closed bars'
    def ingest(self,k,price,ts,now=None):
        now=time.time() if now is None else now
        if not self.active or k not in self.items or not math.isfinite(price) or price<=0 or not math.isfinite(ts) or ts<=0 or ts>now+5:return False
        x=self.items[k]
        if ts<=x['ts']:return False
        x['price']=price; x['ts']=ts
        # For demo time is virtual; real data must be fresh and in continuous regular session.
        local=datetime.fromtimestamp(ts,timezone(timedelta(hours=5,minutes=30)))
        allowed=self.mode=='demo' or (self.connection=='CONNECTED' and self.market=='NORMAL_OPEN' and 0<=now-ts<=30 and local.weekday()<5 and 555<=local.hour*60+local.minute<930)
        if not allowed:return False
        minute=int(ts//60); b=x['bar']; cfg=self.cfg
        # Discard incomplete warmup sequence if ticks skip a full minute.
        if b is not None and minute>b['minute']+1:
            x['bars']=[];x['pending']=None;x['signal']='WARMUP';x['entry_note']='Collecting closed bars';b=None;x['bar']=None
        equity=self.equity(); self.peak=max(self.peak,equity)
        if 100*(1-equity/self.peak)>=cfg.max_drawdown:self.kill()
        exited=False
        if self.halted and x['qty']:self.fill(k,'SELL',price,ts,'Kill switch: fresh tick');exited=True
        elif x['qty'] and (price/x['entry']-1)*100<=-cfg.stop:self.fill(k,'SELL',price,ts,'Tick stop');exited=True
        elif x['qty'] and (price/x['entry']-1)*100>=cfg.target:self.fill(k,'SELL',price,ts,'Tick target');exited=True
        if b is None or minute>b['minute']:
            if b is not None:
                x['bars'].append({**b,'time':datetime.fromtimestamp(b['minute']*60,timezone.utc).isoformat()});x['bars']=x['bars'][-300:]
                rows=x['bars'];i=len(rows)-1
                sig=signal(rows,i,cfg,indicators(rows,cfg)) if len(rows)>max(cfg.slow,14 if cfg.strategy=='rsi' else 0) else 'WARMUP';x['signal']=sig
                if sig!='BUY' and not x['qty']:x['entry_note']='Collecting closed bars' if sig=='WARMUP' else 'No entry signal'
                # Closed-bar signal, simulated fill at first observed tick of following minute.
                if not self.halted and not exited and sig=='BUY' and not x['qty'] and (self.mode=='demo' or all(not v['qty'] or 0<=now-v['ts']<=30 for v in self.items.values())):self.fill(k,'BUY',price,ts,'Closed minute signal')
                elif sig=='SELL' and x['qty']:self.fill(k,'SELL',price,ts,'Closed minute signal')
            x['bar']=dict(minute=minute,open=price,high=price,low=price,close=price,volume=0)
            self.equity_history.append(dict(time=ts,value=self.equity()));self.equity_history=self.equity_history[-500:]
        else:
            b['high']=max(b['high'],price);b['low']=min(b['low'],price);b['close']=price
        eq=self.equity();self.peak=max(eq,self.peak);dd=100*(1-eq/self.peak);self.max_dd=max(self.max_dd,dd)
        if dd>=cfg.max_drawdown:self.kill()
        return True
    def demo_step(self):
        self.demo_n+=1; ts=1704100020+self.demo_n*60
        for i,k in enumerate(self.keys):
            p=self.items[k]['price'] or [1000,250,520][i%3]; drift=.002 if (self.demo_n//25)%2==0 else -.002
            for offset in (0,15,30,45):
                p*=math.exp(drift/4+self.rng.gauss(0,.001)); self.ingest(k,p,ts+offset,ts+offset)
    def message(self,msg,now=None):
        if isinstance(msg,(str,bytes)):msg=json.loads(msg)
        if not isinstance(msg,dict):return
        if msg.get('type')=='market_info':self.market=msg.get('marketInfo',{}).get('segmentStatus',{}).get('NSE_EQ','UNKNOWN')
        for k,v in msg.get('feeds',{}).items():
            try:
                t=v['ltpc']; self.ingest(k,float(t['ltp']),float(t['ltt'])/1000,now)
            except (KeyError,TypeError,ValueError,OverflowError):continue
    def snapshot(self):
        now=time.time(); items=[]
        for k,x in self.items.items():
            age=max(0,now-x['ts']) if x['ts'] and self.mode=='live' else None
            items.append(dict(instrument=k,price=x['price'],age_seconds=age,fresh=(self.mode=='demo' or (age is not None and age<=30 and self.connection=='CONNECTED' and self.market=='NORMAL_OPEN' and 555<=((datetime.fromtimestamp(x['ts'],timezone(timedelta(hours=5,minutes=30))).hour*60)+datetime.fromtimestamp(x['ts'],timezone(timedelta(hours=5,minutes=30))).minute)<930)),qty=x['qty'],signal=x['signal'],entry_status=('Halted' if self.halted else 'Feed stopped' if not self.active else 'Position open' if x['qty'] else x['entry_note']),bars=len(x['bars']),candles=x['bars'][-90:],unrealized=x['qty']*(x['price'] or 0)-x['cost'] if x['qty'] else 0))
        return dict(session_id=self.session_id,started_at=self.started_at,mode=self.mode,active=self.active,connection=self.connection,market=self.market,halted=self.halted,capital=self.cfg.capital,allocation=self.cfg.allocation,slow=self.cfg.slow,strategy=self.cfg.strategy,cash=self.cash,equity=self.equity(),net=self.equity()-self.cfg.capital,realized=self.realized,fees=self.fees,max_drawdown=self.max_dd,items=items,orders=self.orders[-100:],equity_history=self.equity_history,real_orders_enabled=False,session_storage='Local archive checkpoint; never resumes automatically')

class StreamController:
    def __init__(self):self.lock=threading.RLock();self.book=None;self.streamer=None;self.generation=0;self.thread=None
    def start(self,mode,cfg):
        with self.lock:
            if self.book and self.book.active:raise ValueError('Stop current session first')
            if self.thread and self.thread.is_alive():raise ValueError('Prior connection still stopping; retry shortly')
            keys=None
            if mode=='live':
                if not os.getenv('UPSTOX_ACCESS_TOKEN','').strip():raise ValueError('Set a new private read-only token in .env')
                keys=list(dict.fromkeys(k.strip() for k in os.getenv('UPSTOX_INSTRUMENT_KEYS','').split(',') if k.strip()))
                if not 1<=len(keys)<=10 or any(not re.fullmatch(r'NSE_EQ\|[A-Z0-9]{12}',k) for k in keys):raise ValueError('Configure 1–10 valid comma-separated NSE equity instrument keys')
                try:import upstox_client
                except ImportError:raise ValueError('Install optional live SDK: pip install -r requirements-live.txt') from None
            self.generation+=1;g=self.generation;self.book=StreamBook(mode,keys,cfg)
            if mode=='live':
                self.thread=threading.Thread(target=self._connect,args=(g,keys),daemon=True);self.thread.start()
            return self.book.snapshot()
    def _connect(self,g,keys):
        stream=None
        def change(status):
            with self.lock:
                if g==self.generation and self.book.active:
                    if status!='CONNECTED':self.book.disconnect()
                    self.book.connection=status
        def receive(msg):
            with self.lock:
                if g==self.generation and self.book.active:
                    try:self.book.message(msg)
                    except (ValueError,TypeError,AttributeError):pass
        try:
            import upstox_client
            c=upstox_client.Configuration();c.access_token=os.environ['UPSTOX_ACCESS_TOKEN'].strip();stream=upstox_client.MarketDataStreamerV3(upstox_client.ApiClient(c),keys,'ltpc')
            stream.on('open',lambda *a:change('CONNECTED'));stream.on('message',receive);stream.on('close',lambda *a:change('DISCONNECTED'));stream.on('error',lambda *a:change('FEED ERROR'));stream.on('reconnecting',lambda *a:change('RECONNECTING'));stream.on('autoReconnectStopped',lambda *a:change('RETRIES EXHAUSTED'))
            stream.auto_reconnect(True,10,3)
            with self.lock:
                if g!=self.generation:return
                self.streamer=stream
            stream.connect()
        except Exception:change('FEED ERROR / CHECK SDK, TOKEN AND NETWORK')
        finally:
            with self.lock: stale=g!=self.generation
            if stale and stream:
                try:stream.auto_reconnect(False,10,1)
                except Exception:pass
                try:stream.disconnect()
                except Exception:pass
    def stop(self):
        with self.lock:
            self.generation+=1;stream=self.streamer;self.streamer=None
            if self.book:self.book.active=False;self.book.connection='STOPPED';self.book.market='UNKNOWN'
        if stream:
            try:stream.auto_reconnect(False,10,1)
            except Exception:pass
            try:stream.disconnect()
            except Exception:pass
    def tick(self):
        with self.lock:
            if self.book and self.book.active and self.book.mode=='demo':self.book.demo_step()
    def snapshot(self):
        with self.lock:return self.book.snapshot() if self.book else dict(active=False,mode='none',items=[],orders=[],real_orders_enabled=False)
    def kill(self):
        with self.lock:
            if self.book:self.book.kill()
            return self.snapshot()
