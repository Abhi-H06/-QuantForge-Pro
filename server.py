"""Local QuantForge research server. No real order submission."""
import asyncio, csv, io, json, os, sqlite3, threading, hashlib, importlib.util, time, re, logging
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
import requests
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from backend.engine import Config, synthetic, indicators, initial, advance, metrics, run, validate_rows, parse_csv
from backend.market import upstox_quotes, MarketError
from backend.stream import StreamController
from backend.research import strategy_scan, intelligence, portfolio, sentiment
from backend.verification import verify_demo
from backend.provider import checked_keys, configured_keys, search_catalogue, news, authorize_socket, KEY
from fastapi import Request
from starlette.middleware.trustedhost import TrustedHostMiddleware
STREAM=StreamController()
ROOT=Path(__file__).resolve().parent
DB=Path(os.getenv('QUANTFORGE_DB',str(ROOT/'quantforge.db')))
LOCK=threading.RLock()
DEMO={s:synthetic(s) for s in ['SIM-ALPHA','SIM-BETA','SIM-GAMMA']}
IND_CACHE={}
LOG=logging.getLogger('quantforge')
ARCHIVE_INTERVAL=10
_archive_last=0.0

@contextmanager
def db():
    c=sqlite3.connect(DB)
    try:
        with c:
            c.execute('CREATE TABLE IF NOT EXISTS session (id INTEGER PRIMARY KEY, data TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS datasets (id TEXT PRIMARY KEY, label TEXT, source TEXT, data TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS stream_archive (id TEXT PRIMARY KEY, updated TEXT NOT NULL, snapshot TEXT NOT NULL)')
            yield c
    finally:
        c.close()

def checkpoint_stream(force=False):
    """Bounded private history. Never restores a running trading session."""
    global _archive_last
    with STREAM.lock:
        b=STREAM.book
        if b is None or (not force and (not b.active or time.monotonic()-_archive_last<ARCHIVE_INTERVAL)):
            return
        snapshot=b.snapshot()
        # Archive more of the ledger than the rolling dashboard displays.
        snapshot['orders']=list(b.orders)
        snapshot['archived_at']=datetime.now(timezone.utc).isoformat()
        payload=json.dumps(snapshot,allow_nan=False)
        with db() as c:
            c.execute('INSERT OR REPLACE INTO stream_archive VALUES (?,?,?)',(b.session_id,snapshot['archived_at'],payload))
            c.execute('DELETE FROM stream_archive WHERE id NOT IN (SELECT id FROM stream_archive ORDER BY updated DESC LIMIT 100)')
        _archive_last=time.monotonic()

def checkpoint_safely(force=False):
    try:
        checkpoint_stream(force)
    except (sqlite3.Error,OSError,ValueError):
        LOG.warning('Session checkpoint failed; export the current session manually')

def new_session(cfg=Config(),symbol='SIM-ALPHA'):
    return dict(config=cfg.__dict__,symbol=symbol,index=100,start=100,state=initial(cfg),running=False,speed=2)

def load_session():
    with db() as c:
        row=c.execute('SELECT data FROM session WHERE id=1').fetchone()
        return json.loads(row[0]) if row else new_session()

def save_session(s):
    with db() as c:c.execute('INSERT OR REPLACE INTO session VALUES (1,?)',(json.dumps(s,allow_nan=False),))

def fetch_dataset(key):
    if key in DEMO:return DEMO[key],key,'SYNTHETIC'
    with db() as c:row=c.execute('SELECT label,source,data FROM datasets WHERE id=?',(key,)).fetchone()
    if not row:raise ValueError('Dataset not found')
    return json.loads(row[2]),row[0],row[1]

def store_dataset(rows,label,source):
    rows=validate_rows(rows); payload=json.dumps(rows,allow_nan=False); key=hashlib.sha256((source+label+payload).encode()).hexdigest()[:16]
    with db() as c:c.execute('INSERT OR REPLACE INTO datasets VALUES (?,?,?,?)',(key,label[:80],source,payload))
    return dict(id=key,label=label[:80],source=source,count=len(rows))

def paper_snapshot(s):
    cfg=Config(**s['config']); rows=DEMO[s['symbol']]; i=s['index']; state=s['state']; ind=indicators(rows[:i+1],cfg); start=max(0,i-119)
    candles=[dict(**r,fast=ind[0][j],slow=ind[1][j],rsi=ind[2][j]) for j,r in enumerate(rows[start:i+1],start)]
    return dict(config=s['config'],symbol=s['symbol'],index=i,total=len(rows),running=s['running'],speed=s['speed'],state={k:v for k,v in state.items() if k not in ('orders','equity')},metrics=metrics(state,cfg,rows,s['start'],i),candles=candles,orders=state['orders'][-100:],equity=state['equity'],source='SYNTHETIC REPLAY')

def step(s):
    rows=DEMO[s['symbol']]; cfg=Config(**s['config']); key=(s['symbol'],cfg)
    if key not in IND_CACHE:
        if len(IND_CACHE)>64:IND_CACHE.clear()
        IND_CACHE[key]=indicators(rows,cfg)
    if s['index']+1>=len(rows):s['running']=False;return
    s['index']+=1;advance(s['state'],rows,s['index'],cfg,IND_CACHE[key])
    if s['index']==len(rows)-1:s['running']=False

def tick():
    with LOCK:
        s=load_session()
        if s['running']:
            for _ in range(s['speed']):step(s)
            save_session(s)

async def worker():
    while True:
        await asyncio.sleep(2)
        await asyncio.to_thread(tick)
        await asyncio.to_thread(STREAM.tick)
        await asyncio.to_thread(checkpoint_safely)

@asynccontextmanager
async def lifespan(app):
    with LOCK:
        s=load_session();s['running']=False;save_session(s)
    task=asyncio.create_task(worker())
    try:yield
    finally:
        await asyncio.to_thread(STREAM.stop)
        await asyncio.to_thread(checkpoint_safely,True)
        task.cancel()
        try:await task
        except asyncio.CancelledError:pass

app=FastAPI(title='QuantForge Pro',version='3.2.0',lifespan=lifespan)
@app.get('/')
def home():
    from fastapi.responses import RedirectResponse
    return RedirectResponse('/advanced')
@app.get('/demo')
def demo_page():return FileResponse(ROOT/'static'/'index.html')
@app.get('/app.js')
def js():return FileResponse(ROOT/'static'/'app.js',media_type='text/javascript')
@app.get('/style.css')
def css():return FileResponse(ROOT/'static'/'style.css',media_type='text/css')
@app.get('/api/health')
def health():return dict(status='ok',real_orders_enabled=False,broker_token_configured=bool(os.getenv('UPSTOX_ACCESS_TOKEN','').strip()))
@app.get('/api/datasets')
def datasets():
    with db() as c:rows=c.execute('SELECT id,label,source,data FROM datasets').fetchall()
    return [dict(id=k,label=k,source='SYNTHETIC',count=len(v)) for k,v in DEMO.items()]+[dict(id=k,label=l,source=s,count=len(json.loads(d))) for k,l,s,d in rows]

class ImportCSV(BaseModel):
    name:str=Field(min_length=1,max_length=80)
    csv_text:str=Field(min_length=1,max_length=2000000)
@app.post('/api/import/csv')
def import_csv(body:ImportCSV):
    try:return store_dataset(parse_csv(body.csv_text),body.name,'LOCAL CSV')
    except ValueError as e:raise HTTPException(400,str(e)) from None

class History(BaseModel):
    instrument_key:str=Field(min_length=3,max_length=100)
    start:date
    end:date
@app.post('/api/import/upstox')
def history(body:History):
    token=os.getenv('UPSTOX_ACCESS_TOKEN','').strip()
    if not token:raise HTTPException(400,'Configure UPSTOX_ACCESS_TOKEN in .env and restart.')
    today=datetime.now(timezone(timedelta(hours=5,minutes=30))).date()
    if body.end>=today or body.start>=body.end or (body.end-body.start).days>3650:raise HTTPException(400,'Choose completed dates before today, at most 10 years.')
    if not KEY.fullmatch(body.instrument_key):raise HTTPException(400,'Use a valid NSE_EQ or BSE_EQ instrument key.')
    url=f'https://api.upstox.com/v3/historical-candle/{quote(body.instrument_key,safe="")}/days/1/{body.end}/{body.start}'
    try:
        res=requests.get(url,headers={'Authorization':f'Bearer {token}','Accept':'application/json'},timeout=20,allow_redirects=False)
        if res.status_code!=200:raise HTTPException(502,f'Upstox HTTP {res.status_code}; verify token and key.')
        payload=res.json()
        if payload.get('status')!='success':raise ValueError('Unexpected provider response')
        rows=[dict(zip(('time','open','high','low','close','volume'),c[:6])) for c in payload['data']['candles']]
        return store_dataset(rows,body.instrument_key,'UPSTOX DAILY')
    except requests.RequestException:raise HTTPException(502,'Upstox network error') from None
    except (ValueError,TypeError,KeyError,AttributeError) as e:raise HTTPException(400,'Invalid or insufficient provider candles: '+str(e)[:150]) from None

@app.get('/api/quotes')
def quotes():
    try:return upstox_quotes()
    except MarketError as e:raise HTTPException(503,str(e)) from None

class Settings(BaseModel):
    strategy:str='sma';fast:int=10;slow:int=30;capital:float=100000;allocation:float=25;risk:float=1;stop:float=3;target:float=7;max_drawdown:float=10;fee_bps:float=10;slip_bps:float=5
class Backtest(Settings):
    dataset:str='SIM-ALPHA';segment:str='test'
@app.post('/api/backtest')
def backtest(body:Backtest):
    try:
        d=body.model_dump(); key=d.pop('dataset'); seg=d.pop('segment'); cfg=Config(**d); rows,label,source=fetch_dataset(key); split=int(len(rows)*.7)
        start,end=(cfg.slow,split-1) if seg=='train' else (max(cfg.slow,split),len(rows)-1) if seg=='test' else (cfg.slow,len(rows)-1) if seg=='all' else (-1,-1)
        if start<0 or end-start<2:raise ValueError('Invalid segment or insufficient candles for selected lookback')
        state,m,ind=run(rows,cfg,start,end)
        candles=[dict(**rows[i],fast=ind[0][i],slow=ind[1][i],rsi=ind[2][i]) for i in range(start,end+1)]
        benchmark=[dict(time=rows[i]['time'],value=cfg.capital*rows[i]['close']/rows[start]['open']) for i in range(start,end+1)]
        return dict(label=label,source=source,segment=seg,from_date=rows[start]['time'],to_date=rows[end]['time'],metrics=m,candles=candles,equity=state['equity'],benchmark=benchmark,orders=state['orders'],state={k:v for k,v in state.items() if k not in ('orders','equity')})
    except ValueError as e:raise HTTPException(400,str(e)) from None
class PaperConfig(Settings):
    symbol:str='SIM-ALPHA'
@app.post('/api/paper/reset')
def reset(body:PaperConfig):
    try:
        d=body.model_dump(); symbol=d.pop('symbol'); cfg=Config(**d)
        if symbol not in DEMO:raise ValueError('Paper replay accepts synthetic symbols only')
        with LOCK:s=new_session(cfg,symbol);save_session(s);return paper_snapshot(s)
    except ValueError as e:raise HTTPException(400,str(e)) from None
class Control(BaseModel):
    action:str;speed:int=2
@app.post('/api/paper/control')
def control(body:Control):
    with LOCK:
        s=load_session()
        if body.action=='start':
            if s['index']>=len(DEMO[s['symbol']])-1:raise HTTPException(400,'Replay ended; reset session.')
            s['running']=True
        elif body.action=='pause':s['running']=False
        elif body.action=='step':
            if s['running']:raise HTTPException(400,'Pause before stepping.')
            step(s)
        elif body.action=='kill':
            st=s['state'];st['halted']=True;st['pending']=dict(side='SELL',reason='Manual kill switch') if st['qty'] else None;s['running']=False
        elif body.action=='speed':
            if body.speed not in (1,2,5,10):raise HTTPException(400,'Invalid speed')
            s['speed']=body.speed
        else:raise HTTPException(400,'Unknown action')
        save_session(s);return paper_snapshot(s)
@app.get('/api/paper')
def paper():
    with LOCK:return paper_snapshot(load_session())
@app.websocket('/ws/paper')
async def websocket(ws:WebSocket):
    origin=ws.headers.get("origin")
    if origin and origin not in ("http://"+ws.headers.get("host",""),"https://"+ws.headers.get("host","")):
        await ws.close(code=1008);return
    await ws.accept()
    try:
        while True:
            await ws.send_json(await asyncio.to_thread(paper));await asyncio.sleep(2)
    except (WebSocketDisconnect,RuntimeError):pass
@app.get('/api/paper/export')
def export():
    with LOCK:orders=load_session()['state']['orders']
    out=io.StringIO();writer=csv.DictWriter(out,fieldnames=['time','side','qty','price','fee','pnl','reason']);writer.writeheader();writer.writerows(orders)
    return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=paper_trades.csv'})
# Keep local only; do not expose private market data or mutable endpoints publicly.
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost','testserver'])
@app.middleware('http')
async def local_guard(request:Request, call_next):
    origin=request.headers.get('origin')
    if request.method not in ('GET','HEAD','OPTIONS') and origin and origin not in ('http://'+request.headers.get('host',''),'https://'+request.headers.get('host','')):
        return Response('Cross-origin mutation blocked',status_code=403)
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff';response.headers['X-Frame-Options']='DENY';response.headers['Cache-Control']='no-store'
    return response
@app.get('/advanced')
def advanced_page():return FileResponse(ROOT/'static'/'advanced.html')
@app.get('/advanced.js')
def advanced_js():return FileResponse(ROOT/'static'/'advanced.js',media_type='text/javascript')
class StreamSettings(Settings):
    mode:str='demo';fast:int=5;slow:int=15
    instruments:list[str]|None=Field(default=None,max_length=10)
@app.post('/api/stream/start')
def stream_start(body:StreamSettings):
    try:
        d=body.model_dump();mode=d.pop('mode'); keys=d.pop('instruments')
        if mode not in ('demo','live'):raise ValueError('Choose demo or live')
        result=STREAM.start(mode,Config(**d),keys);checkpoint_safely(True);return result
    except ValueError as e:raise HTTPException(400,str(e)) from None
@app.get('/api/stream')
def stream_status():return STREAM.snapshot()
@app.post('/api/stream/stop')
def stream_stop():
    STREAM.stop();checkpoint_safely(True);return STREAM.snapshot()
@app.post('/api/stream/kill')
def stream_kill():
    result=STREAM.kill();checkpoint_safely(True);return result
class ResearchRequest(Settings):
    dataset:str='SIM-ALPHA'
    provider_only:bool=False
@app.post('/api/research/strategies')
def research_strategies(body:ResearchRequest):
    try:
        d=body.model_dump();strict=d.pop('provider_only');rows,label,source=fetch_dataset(d.pop('dataset'))
        if strict and source!='UPSTOX DAILY':raise ValueError('Actual-data mode requires imported Upstox daily history.')
        return dict(label=label,source=source,**strategy_scan(rows,Config(**d)))
    except ValueError as e:raise HTTPException(400,str(e)) from None
@app.post('/api/research/ml')
def research_ml(body:ResearchRequest):
    try:
        rows,label,source=fetch_dataset(body.dataset)
        if body.provider_only and source!='UPSTOX DAILY':raise ValueError('Actual-data mode requires imported Upstox daily history.')
        return dict(label=label,source=source,**intelligence(rows))
    except ValueError as e:raise HTTPException(400,str(e)) from None
    except ImportError:raise HTTPException(503,'Install scikit-learn from requirements.txt') from None
class PortfolioRequest(BaseModel):
    datasets:list[str]=Field(min_length=2,max_length=10)
    provider_only:bool=False
@app.post('/api/research/portfolio')
def research_portfolio(body:PortfolioRequest):
    try:
        if len(set(body.datasets))!=len(body.datasets):raise ValueError('Choose unique datasets')
        series={};sources=[]
        for key in body.datasets:
            rows,label,source=fetch_dataset(key)
            if body.provider_only and source!='UPSTOX DAILY':raise ValueError('Actual-data mode requires imported Upstox daily history.')
            series[f'{label} [{key}]']=rows;sources.append(source)
        return dict(sources=sources,**portfolio(series))
    except ValueError as e:raise HTTPException(400,str(e)) from None
class Headline(BaseModel):
    text:str=Field(min_length=1,max_length=2000)
@app.post('/api/research/sentiment')
def research_sentiment(body:Headline):return sentiment(body.text)
@app.post('/api/verify/demo')
def verify_offline_demo():
    return verify_demo()

@app.get('/api/diagnostics')
def diagnostics():
    current=STREAM.snapshot()
    keys=list(dict.fromkeys(k.strip() for k in os.getenv('UPSTOX_INSTRUMENT_KEYS','').split(',') if k.strip()))
    try:
        with db() as c:
            count=c.execute('SELECT count(*) FROM stream_archive').fetchone()[0]
        database='ready'
    except sqlite3.Error:
        database='error';count=None
    return dict(version=app.version,server='ready',database=database,archive_count=count,
                token_configured=bool(os.getenv('UPSTOX_ACCESS_TOKEN','').strip()),
                instrument_count=len(keys),valid_instrument_configuration=bool(1<=len(keys)<=10 and all(KEY.fullmatch(k) for k in keys)),
                live_sdk_installed=True,transport='Direct V3 authorization + TLS WebSocket + Protobuf',feed_detail=current.get('detail','Idle'),frames=current.get('frames',0),last_frame_at=current.get('last_frame_at'),
                feed=current.get('connection','IDLE'),mode=current['mode'],market=current.get('market','UNKNOWN'),
                fresh_symbols=sum(bool(x['fresh']) for x in current['items']) if current['active'] else 0,
                real_orders_enabled=False,server_time=datetime.now(timezone.utc).isoformat())

@app.get('/api/archive')
def archives():
    current=STREAM.snapshot()
    with db() as c:
        rows=c.execute('SELECT id,updated,snapshot FROM stream_archive ORDER BY updated DESC LIMIT 100').fetchall()
    out=[]
    for key,updated,payload in rows:
        d=json.loads(payload)
        status='RUNNING' if current.get('session_id')==key and current['active'] else 'INTERRUPTED' if d['active'] else 'STOPPED'
        out.append(dict(id=key,updated=updated,started_at=d['started_at'],mode=d['mode'],strategy=d['strategy'],status=status,
                        capital=d['capital'],equity=d['equity'],net=d['net'],fees=d['fees'],drawdown=d['max_drawdown'],
                        fills=len(d['orders']),open_positions=sum(x['qty']>0 for x in d['items']),halted=d['halted']))
    return out

def get_archive(session_id):
    if not re.fullmatch(r'[a-f0-9]{32}',session_id):raise HTTPException(404,'Session not found')
    with db() as c:
        row=c.execute('SELECT snapshot FROM stream_archive WHERE id=?',(session_id,)).fetchone()
    if not row:raise HTTPException(404,'Session not found')
    return json.loads(row[0])

@app.get('/api/archive/{session_id}')
def archive_detail(session_id:str):
    d=get_archive(session_id)
    d['archive_only']=True
    return d

@app.get('/api/archive/{session_id}/trades.csv')
def archive_csv(session_id:str):
    d=get_archive(session_id)
    out=io.StringIO(); fields=['time','instrument','side','qty','price','fee','pnl','reason']; w=csv.DictWriter(out,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(d['orders'])
    return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="quantforge_{session_id[:8]}_private_trades.csv"'})

@app.get('/api/archive/{session_id}/report.json')
def archive_json(session_id:str):
    d=get_archive(session_id);d['archive_only']=True
    return Response(json.dumps(d,indent=2,allow_nan=False),media_type='application/json',headers={'Content-Disposition':f'attachment; filename="quantforge_{session_id[:8]}_private_report.json"'})


# Genuine provider-only workflows. No synthetic fallback.
@app.get('/api/catalogue')
def stock_catalogue(q:str=Query('',max_length=100),exchange:str=Query('ALL',pattern='^(ALL|NSE|BSE)$'),page:int=Query(1,ge=1,le=10000),refresh:bool=False):
    try:return search_catalogue(q,exchange,page,40,refresh)
    except MarketError as e:raise HTTPException(503,str(e)) from None
@app.get('/api/instruments/configured')
def instruments_configured():
    return dict(keys=[k for k in configured_keys() if KEY.fullmatch(k)][:10])
class InstrumentSelection(BaseModel):
    instruments:list[str]=Field(min_length=1,max_length=10)
@app.post('/api/market/quotes')
def selected_quotes(body:InstrumentSelection):
    try:return upstox_quotes(checked_keys(body.instruments))
    except ValueError as e:raise HTTPException(400,str(e)) from None
    except MarketError as e:raise HTTPException(503,str(e)) from None
class StockNews(BaseModel):
    instruments:list[str]=Field(min_length=1,max_length=30)
    page:int=Field(default=1,ge=1,le=100)
@app.post('/api/market/news')
def stock_news(body:StockNews):
    try:return news(body.instruments,body.page)
    except ValueError as e:raise HTTPException(400,str(e)) from None
    except MarketError as e:raise HTTPException(503,str(e)) from None
@app.post('/api/market/probe-feed')
def probe_feed():
    try:
        authorize_socket()
        return dict(status='AUTHORIZED',detail='One-time WebSocket authorization succeeded. Start a live session to verify handshake and incoming frames; authorization alone does not verify streaming.')
    except MarketError as e:raise HTTPException(503,str(e)) from None

if __name__=='__main__':
    import uvicorn
    uvicorn.run(app,host='127.0.0.1',port=8003)
