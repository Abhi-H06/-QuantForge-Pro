"""Read-only Upstox data. All credentials and private payloads stay server-side."""
import gzip, io, json, math, os, re, threading, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
import requests
from .market import MarketError
from .research import sentiment

KEY = re.compile(r'(?:NSE_EQ|BSE_EQ)\|[A-Z0-9]{12}\Z')
MASTER = 'https://assets.upstox.com/market-quote/instruments/exchange/{}.json.gz'
CACHE = Path(__file__).resolve().parents[1] / 'private' / 'instrument_catalogue.json'
CACHE_TTL = 12 * 3600
_catalogue_lock = threading.RLock()

def timestamp(): return datetime.now(timezone.utc).isoformat()

def checked_keys(keys, maximum=10):
    keys = list(dict.fromkeys(keys))
    if not 1 <= len(keys) <= maximum or any(not isinstance(k,str) or not KEY.fullmatch(k) for k in keys):
        raise ValueError(f'Choose 1 to {maximum} unique NSE/BSE equity instrument keys.')
    return keys

def configured_keys():
    return [k.strip() for k in os.getenv('UPSTOX_INSTRUMENT_KEYS','').split(',') if k.strip()]

def provider_get(path, params=None):
    token = os.getenv('UPSTOX_ACCESS_TOKEN','').strip()
    if not token: raise MarketError('Configure a valid replacement UPSTOX_ACCESS_TOKEN in .env and restart.')
    try:
        r = requests.get('https://api.upstox.com'+path, params=params, headers={'Accept':'application/json','Authorization':'Bearer '+token}, timeout=(8,20), allow_redirects=False)
    except requests.RequestException:
        raise MarketError('Upstox network connection failed. Check internet, firewall and DNS.') from None
    if r.status_code != 200:
        info = {401:'Token invalid or expired. Replace it in .env and restart.',403:'API permission denied. Check Analytics Token access and account status.',429:'Rate limit reached. Retry later.'}.get(r.status_code,'Check provider availability and requested instruments.')
        raise MarketError(f'Upstox HTTP {r.status_code}. {info}')
    try:
        d = r.json()
        if d.get('status') != 'success' or 'data' not in d: raise ValueError
        return d
    except (ValueError, AttributeError, TypeError):
        raise MarketError('Upstox returned an unexpected response.') from None

def authorize_socket():
    d = provider_get('/v3/feed/market-data-feed/authorize')
    try:
        url = d['data']['authorized_redirect_uri']; parsed = urlparse(url)
        host = parsed.hostname or ''
        if parsed.scheme != 'wss' or not (host == 'upstox.com' or host.endswith('.upstox.com')) or parsed.username or parsed.password or parsed.fragment: raise ValueError
        return url
    except (KeyError, TypeError, ValueError, AttributeError):
        raise MarketError('Invalid authorized WebSocket endpoint returned by provider.') from None

def parse_master(raw, exchange):
    if not isinstance(raw,list): raise ValueError('Instrument master is not an array')
    found = {}
    for row in raw:
        if not isinstance(row,dict): continue
        key = str(row.get('instrument_key',''))
        if row.get('segment') != exchange+'_EQ' or not KEY.fullmatch(key) or not key.startswith(exchange+'_EQ|'): continue
        symbol = str(row.get('trading_symbol') or row.get('short_name') or '').strip()
        name = str(row.get('name') or symbol).strip()
        if not symbol: continue
        found[key] = dict(key=key, symbol=symbol[:100], name=name[:250], exchange=exchange, instrument_type=str(row.get('instrument_type',''))[:40], isin=key.split('|')[1], lot_size=row.get('lot_size'))
    if not found: raise ValueError('No equity-segment instruments in master')
    return list(found.values())

def download_master(exchange):
    # Fixed official endpoints, no user-provided URLs. Bound both compressed and decompressed data.
    try:
        with requests.get(MASTER.format(exchange),stream=True,timeout=(10,45),allow_redirects=False) as res:
            if res.status_code!=200: raise MarketError(f'{exchange} catalogue HTTP {res.status_code}')
            data=bytearray()
            for chunk in res.iter_content(65536):
                data.extend(chunk)
                if len(data)>50_000_000: raise MarketError('Instrument master exceeds download limit')
        blob=bytes(data)
        if blob.startswith(b'\x1f\x8b'):
            with gzip.GzipFile(fileobj=io.BytesIO(blob)) as gz: blob=gz.read(150_000_001)
        if len(blob)>150_000_000: raise MarketError('Instrument master exceeds decompression limit')
        return parse_master(json.loads(blob),exchange)
    except (requests.RequestException, ValueError, OSError, EOFError):
        raise MarketError(f'Could not load {exchange} instrument catalogue. Retry with internet access.') from None

def catalogue(force=False):
    with _catalogue_lock:
        old={}
        try: old=json.loads(CACHE.read_text(encoding='utf-8'))
        except (OSError,ValueError): pass
        if not force and old.get('items') and time.time()-old.get('epoch',0)<CACHE_TTL: return {**old,'stale':False}
        try:
            rows=download_master('NSE')+download_master('BSE')
            rows.sort(key=lambda r:(r['symbol'].casefold(),r['exchange'],r['key']))
            data={'source':'UPSTOX BOD INSTRUMENT MASTER','updated_at':timestamp(),'epoch':time.time(),'items':rows}
            try:
                CACHE.parent.mkdir(parents=True,exist_ok=True); tmp=CACHE.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8');tmp.replace(CACHE)
            except OSError: pass
            return {**data,'stale':False}
        except MarketError:
            if old.get('items'): return {**old,'stale':True}
            raise

def search_catalogue(query='',exchange='ALL',page=1,limit=40,force=False):
    data=catalogue(force); q=query.strip().casefold(); rows=[]
    for r in data['items']:
        if exchange!='ALL' and r['exchange']!=exchange: continue
        if q and not any(q in r[k].casefold() for k in ('symbol','name','isin','key')): continue
        rows.append(r)
    if q: rows.sort(key=lambda r:(r['symbol'].casefold()!=q,not r['symbol'].casefold().startswith(q),r['symbol'].casefold(),r['exchange']))
    start=(page-1)*limit
    return dict(source=data['source'],updated_at=data['updated_at'],stale=data['stale'],catalogue_count=len(data['items']),total=len(rows),page=page,limit=limit,items=rows[start:start+limit])

def news(keys,page=1):
    keys=checked_keys(keys,30)
    d=provider_get('/v2/news',{'category':'instrument_keys','instrument_keys':','.join(keys),'page_number':page,'page_size':30})
    try:
        data=d['data']; articles=[]; seen={}
        if not isinstance(data,dict): raise ValueError
        for key,items in data.items():
            if key not in keys or not isinstance(items,list): continue
            for item in items:
                heading=str(item.get('heading') or '').strip()[:600]
                if not heading: continue
                summary=str(item.get('summary') or '').strip()[:1800]
                link=str(item.get('article_link') or '')[:2000]; parsed=urlparse(link)
                if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password: link=''
                published=None
                try: published=datetime.fromtimestamp(float(item['published_time'])/1000,timezone.utc).isoformat()
                except (ValueError,KeyError,TypeError,OverflowError,OSError): pass
                dedup=(link or heading,published)
                if dedup in seen:
                    if key not in seen[dedup]['instruments']: seen[dedup]['instruments'].append(key)
                    continue
                article=dict(heading=heading,summary=summary,url=link,published_at=published,instruments=[key],sentiment=sentiment(heading+' '+summary))
                seen[dedup]=article;articles.append(article)
        articles.sort(key=lambda a:a['published_at'] or '',reverse=True)
        return dict(source='UPSTOX NEWS',retrieved_at=timestamp(),articles=articles,page=d.get('metadata',{}).get('page',{}),method='Headline and summary lexical sentiment; not a forecast or execution signal.')
    except (ValueError,TypeError,AttributeError,KeyError):
        raise MarketError('Unexpected Upstox news response format.') from None
