"""Read-only market data adapters. No order submission functions."""
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
URL = 'https://api.upstox.com/v3/market-quote/ltp'

class MarketError(Exception):
    pass

def now():
    return datetime.now(timezone.utc).isoformat()

def demo_quotes():
    t = time.monotonic() / 12
    rows = []
    for i, (name, base) in enumerate([('DEMO-A', 1000), ('DEMO-B', 250), ('DEMO-C', 520)]):
        price = round(base * (1 + .012 * math.sin(t + i) + .005 * math.cos(2*t + i)), 2)
        rows.append({'symbol': name, 'last_price': price})
    return {'source': 'DEMO', 'retrieved_at': now(), 'quotes': rows}

def upstox_quotes(keys=None):
    token = os.getenv('UPSTOX_ACCESS_TOKEN', '').strip()
    keys = ','.join(keys) if keys is not None else os.getenv('UPSTOX_INSTRUMENT_KEYS', '').strip()
    if not token or not keys:
        raise MarketError('Set UPSTOX_ACCESS_TOKEN and UPSTOX_INSTRUMENT_KEYS in .env.')
    try:
        response = requests.get(URL, params={'instrument_key': keys}, headers={'Accept': 'application/json', 'Authorization': f'Bearer {token}'}, timeout=10, allow_redirects=False)
    except requests.RequestException:
        raise MarketError('Could not connect to Upstox. Check internet access.') from None
    if response.status_code in (401, 403):
        raise MarketError('Upstox rejected the token or permission. Check your access token and app access.')
    if response.status_code == 429:
        raise MarketError('Upstox rate limit reached. Try again later.')
    if response.status_code != 200:
        raise MarketError(f'Upstox returned HTTP {response.status_code}. Check instrument keys and API access.')
    try:
        payload = response.json()
        if payload.get('status') != 'success':
            raise ValueError
        rows = [{'symbol': str(name), 'instrument_key': quote.get('instrument_token'), 'last_price': float(quote['last_price']), 'previous_close': quote.get('cp'), 'volume': quote.get('volume')} for name, quote in payload['data'].items()]
        if not rows or any(not math.isfinite(r['last_price']) or r['last_price'] < 0 for r in rows):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise MarketError('Upstox returned an unexpected or empty quote response.') from None
    return {'source': 'UPSTOX', 'retrieved_at': now(), 'quotes': rows}

def get_quotes():
    mode = os.getenv('MARKET_MODE', 'DEMO').strip().upper()
    if mode == 'DEMO':
        return demo_quotes()
    if mode == 'UPSTOX':
        return upstox_quotes()
    raise MarketError('MARKET_MODE must be DEMO or UPSTOX.')
