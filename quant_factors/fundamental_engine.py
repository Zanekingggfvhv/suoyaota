#!/usr/bin/env python3
"""Fundamental Analysis Engine — unified scoring for A-shares, US stocks, and crypto.

Usage:
    python fundamental_engine.py 600519        # A-share
    python fundamental_engine.py AAPL          # US stock
    python fundamental_engine.py BTCUSDT       # Crypto
    python fundamental_engine.py 600519 --json # JSON output

Scoring dimensions (0-100 each):
    Value (估值)   — how cheap/expensive
    Quality (质量)  — profitability & efficiency
    Growth (成长)   — revenue/earnings momentum
    Safety (安全)   — balance sheet & liquidity health
"""
import sys, os, json, time, urllib.request
from datetime import datetime, timezone

# ── Helpers ───────────────────────────────────────────────────────────
def percentile_rank(values: list[float], current: float, lower_is_better: bool = False) -> float:
    """Return 0-1 percentile rank of `current` within historical `values`.
    lower_is_better=True means low current → high score (e.g. debt ratio)."""
    if not values or len(values) < 3:
        return 0.5
    sorted_vals = sorted(values)
    rank = sum(1 for v in sorted_vals if v <= current) / len(sorted_vals)
    return 1 - rank if lower_is_better else rank

def clamp(v: float, lo: float = 0, hi: float = 100) -> float:
    return max(lo, min(hi, v))


# ══════════════════════════════════════════════════════════════════════
#  1. A-SHARE FUNDAMENTALS
# ══════════════════════════════════════════════════════════════════════
def fetch_a_share_fundamentals(code: str) -> dict:
    """Fetch A-share fundamental data via AKShare."""
    try:
        import akshare as ak
        df = ak.stock_financial_abstract_ths(symbol=code, indicator='按报告期')
        if df is None or len(df) == 0:
            return {}
    except Exception as e:
        print(f'  [warn] AKShare fetch failed: {e}')
        return {}

    # Parse numeric values from Chinese-format strings (e.g. "272.43亿", "52.22%")
    def parse_num(v) -> float | None:
        if v is None or v == '' or v == 'False' or (isinstance(v, float) and v != v):
            return None
        if isinstance(v, (int, float)):
            return float(v)
        s = str(v).strip().replace(',', '').replace(' ', '')
        try:
            if s.endswith('亿'):
                return float(s[:-1]) * 1e8
            if s.endswith('万'):
                return float(s[:-1]) * 1e4
            if s.endswith('%'):
                return float(s[:-1])
            return float(s)
        except ValueError:
            return None

    # Build historical series
    history = []
    for _, row in df.iterrows():
        d = str(row.get('报告期', ''))[:10]
        history.append({
            'date': d,
            'revenue': parse_num(row.get('营业总收入')),
            'net_profit': parse_num(row.get('净利润')),
            'eps': parse_num(row.get('基本每股收益')),
            'bps': parse_num(row.get('每股净资产')),
            'roe': parse_num(row.get('净资产收益率')),
            'gross_margin': parse_num(row.get('销售毛利率')),
            'net_margin': parse_num(row.get('销售净利率')),
            'debt_ratio': parse_num(row.get('资产负债率')),
            'current_ratio': parse_num(row.get('流动比率')),
            'quick_ratio': parse_num(row.get('速动比率')),
            'equity_debt_ratio': parse_num(row.get('产权比率')),
            'cf_per_share': parse_num(row.get('每股经营现金流')),
            'rev_yoy': parse_num(row.get('营业总收入同比增长率')),
            'profit_yoy': parse_num(row.get('净利润同比增长率')),
            'inventory_turnover': parse_num(row.get('存货周转率')),
        })
    # Sort by date, take latest valid
    history.sort(key=lambda h: h.get('date', '0000'))
    latest = {}
    for h in reversed(history):
        if h.get('eps') and h.get('bps') and h['eps'] > 0:
            latest = h
            break
    if not latest:
        latest = history[-1] if history else {}
    return {'code': code, 'market': 'a_share', 'latest': latest, 'history': history,
            'name': _a_share_name(code)}


def _a_share_name(code: str) -> str:
    """Get stock name from AKShare."""
    try:
        import akshare as ak
        df = ak.stock_info_a_code_name()
        match = df[df['code'] == code]
        if len(match) > 0:
            return str(match.iloc[0]['name'])
    except:
        pass
    return code


def score_a_share(data: dict) -> dict:
    """Compute 0-100 scores for A-share fundamentals."""
    hist = data.get('history', [])
    cur = data.get('latest', {})
    if not hist or not cur:
        return {'value': 50, 'quality': 50, 'growth': 50, 'safety': 50, 'total': 50}

    # ── Value (30%) — PE/PB percentiles ──
    cur_eps = cur.get('eps')
    cur_bps = cur.get('bps')

    val_score = 50
    # Compute PE from same-row EPS/BPS pairs
    pe_vals = []
    for h in hist:
        eps = h.get('eps')
        bps = h.get('bps')
        if eps and bps and eps > 0:
            pe_vals.append(bps / eps)

    if cur_eps and cur_bps and cur_eps > 0 and pe_vals:
        cur_pe = cur_bps / cur_eps
        pe_rank = percentile_rank(pe_vals, cur_pe, lower_is_better=True)
        val_score = clamp(pe_rank * 100, 10, 95)

    # ── Quality (25%) — ROE + margins ──
    roe = cur.get('roe')
    roe_vals = [h['roe'] for h in hist if h.get('roe')]
    roe_rank = percentile_rank(roe_vals, roe) if roe and roe_vals else 0.5

    gm = cur.get('gross_margin')
    nm = cur.get('net_margin')
    gm_score = clamp(gm * 1.25, 10, 95) if gm else 50  # 80%+ gross margin → 100
    nm_score = clamp(nm * 2.5, 10, 95) if nm else 50   # 40%+ net margin → 100

    q_score = roe_rank * 40 + gm_score * 0.3 + nm_score * 0.3
    quality_score = clamp(q_score, 10, 95)

    # ── Growth (25%) — revenue & profit YoY ──
    rev_yoy = cur.get('rev_yoy')
    profit_yoy = cur.get('profit_yoy')
    rev_score = clamp(50 + (rev_yoy or 0) * 2, 10, 95)
    profit_score = clamp(50 + (profit_yoy or 0) * 2, 10, 95)
    growth_score = clamp(rev_score * 0.5 + profit_score * 0.5, 10, 95)

    # ── Safety (20%) — debt ratio + liquidity ──
    debt = cur.get('debt_ratio')
    current = cur.get('current_ratio')
    debt_score = clamp(100 - (debt or 50) * 1.2, 10, 95) if debt else 50
    liq_score = clamp((current or 1.5) * 25, 10, 95)
    safety_score = clamp(debt_score * 0.6 + liq_score * 0.4, 10, 95)

    total = val_score * 0.30 + quality_score * 0.25 + growth_score * 0.25 + safety_score * 0.20

    return {
        'value': round(val_score, 1),
        'quality': round(quality_score, 1),
        'growth': round(growth_score, 1),
        'safety': round(safety_score, 1),
        'total': round(total, 1),
        'details': {
            'PE_proxy': f'{cur_pe:.1f}x' if cur_pe else 'N/A',
            'ROE': f'{cur.get("roe","?")}%',
            'gross_margin': f'{cur.get("gross_margin","?")}%',
            'net_margin': f'{cur.get("net_margin","?")}%',
            'revenue_YoY': f'{cur.get("rev_yoy","?")}%',
            'profit_YoY': f'{cur.get("profit_yoy","?")}%',
            'debt_ratio': f'{cur.get("debt_ratio","?")}%',
            'current_ratio': f'{cur.get("current_ratio","?")}',
        }
    }


# ══════════════════════════════════════════════════════════════════════
#  2. US STOCK FUNDAMENTALS
# ══════════════════════════════════════════════════════════════════════
def fetch_us_stock_fundamentals(symbol: str) -> dict:
    """Fetch US stock fundamental data via AKShare."""
    try:
        import akshare as ak
        df = ak.stock_financial_us_analysis_indicator_em(symbol=symbol.upper())
        if df is None or len(df) == 0:
            return {}
    except Exception as e:
        print(f'  [warn] AKShare US fetch failed: {e}')
        return {}

    history = []
    for _, row in df.iterrows():
        d = str(row.get('FINANCIAL_DATE', ''))[:10]
        history.append({
            'date': d,
            'revenue': row.get('OPERATE_INCOME'),
            'revenue_yoy': row.get('OPERATE_INCOME_YOY'),
            'gross_profit': row.get('GROSS_PROFIT'),
            'net_profit': row.get('PARENT_HOLDER_NETPROFIT'),
            'net_profit_yoy': row.get('PARENT_HOLDER_NETPROFIT_YOY'),
            'eps': row.get('BASIC_EPS'),
            'roe': row.get('ROE_AVG'),
            'roa': row.get('ROA'),
            'gross_margin': row.get('GROSS_PROFIT_RATIO'),
            'net_margin': row.get('NET_PROFIT_RATIO'),
            'debt_ratio': row.get('DEBT_ASSET_RATIO'),
            'current_ratio': row.get('CURRENT_RATIO'),
            'quick_ratio': row.get('SPEED_RATIO'),
            'equity_ratio': row.get('EQUITY_RATIO'),
            'total_asset_turnover': row.get('TOTAL_ASSETS_TR'),
            'inventory_turnover': row.get('INVENTORY_TR'),
        })
    # Sort by date and take latest valid row (with revenue data)
    history.sort(key=lambda h: h.get('date', '0000'))
    latest = {}
    for h in reversed(history):
        if h.get('revenue') and h['revenue'] > 0:
            latest = h
            break
    if not latest:
        latest = history[-1] if history else {}
    return {'code': symbol.upper(), 'market': 'us_stock', 'latest': latest, 'history': history}


def score_us_stock(data: dict) -> dict:
    """Compute 0-100 scores for US stock fundamentals."""
    hist = data.get('history', [])
    cur = data.get('latest', {})
    if not hist or not cur:
        return {'value': 50, 'quality': 50, 'growth': 50, 'safety': 50, 'total': 50}

    # ── Value — ROE percentile + earnings yield ──
    eps_vals = [h['eps'] for h in hist if h.get('eps') and h['eps'] > 0]
    cur_eps = cur.get('eps') or 0
    roe = cur.get('roe')

    val_score = 50
    if eps_vals and cur_eps > 0:
        eps_rank = percentile_rank(eps_vals, cur_eps, lower_is_better=True)
        roe_bonus = min((roe or 15) / 30, 1.0) * 20
        val_score = clamp(eps_rank * 80 + roe_bonus, 10, 95)

    # ── Quality — ROE + margins ──
    roe_vals = [h['roe'] for h in hist if h.get('roe')]
    roe_rank = percentile_rank(roe_vals, roe) if roe and roe_vals else 0.5
    gm = cur.get('gross_margin') or 40
    nm = cur.get('net_margin') or 10
    quality_score = clamp(roe_rank * 45 + min(gm / 0.7, 30) + min(nm / 0.3, 25), 10, 95)

    # ── Growth — revenue & profit YoY ──
    rev_yoy = cur.get('revenue_yoy') or 0
    profit_yoy = cur.get('net_profit_yoy') or 0
    growth_score = clamp(50 + rev_yoy * 1.5 + profit_yoy * 1.5, 10, 95)

    # ── Safety — debt ratio + current ratio ──
    debt = cur.get('debt_ratio') or 60
    current = cur.get('current_ratio') or 1.2
    debt_score = clamp(100 - debt * 0.8, 10, 95)
    liq_score = clamp(current * 30, 10, 95)
    safety_score = clamp(debt_score * 0.55 + liq_score * 0.45, 10, 95)

    total = val_score * 0.30 + quality_score * 0.25 + growth_score * 0.25 + safety_score * 0.20

    return {
        'value': round(val_score, 1),
        'quality': round(quality_score, 1),
        'growth': round(growth_score, 1),
        'safety': round(safety_score, 1),
        'total': round(total, 1),
        'details': {
            'EPS': f'{cur_eps:.2f}',
            'ROE': f'{cur.get("roe","?"):.1f}%' if cur.get('roe') else 'N/A',
            'ROA': f'{cur.get("roa","?"):.1f}%' if cur.get('roa') else 'N/A',
            'gross_margin': f'{cur.get("gross_margin","?"):.1f}%' if cur.get('gross_margin') else 'N/A',
            'net_margin': f'{cur.get("net_margin","?"):.1f}%' if cur.get('net_margin') else 'N/A',
            'revenue_YoY': f'{cur.get("revenue_yoy","?"):.1f}%' if cur.get('revenue_yoy') else 'N/A',
            'profit_YoY': f'{cur.get("net_profit_yoy","?"):.1f}%' if cur.get('net_profit_yoy') else 'N/A',
            'debt_ratio': f'{cur.get("debt_ratio","?"):.1f}%' if cur.get('debt_ratio') else 'N/A',
            'current_ratio': f'{cur.get("current_ratio","?"):.2f}' if cur.get('current_ratio') else 'N/A',
        }
    }


# ══════════════════════════════════════════════════════════════════════
#  2b. HK STOCK FUNDAMENTALS
# ══════════════════════════════════════════════════════════════════════
def fetch_hk_stock_fundamentals(code: str) -> dict:
    """Fetch HK stock fundamental data via AKShare."""
    try:
        import akshare as ak
        padded = code.zfill(5)  # 700 → 00700
        df = ak.stock_hk_financial_indicator_em(symbol=padded)
        if df is None or len(df) == 0:
            return {}
        row = df.iloc[-1] if len(df) > 0 else {}
    except Exception as e:
        print(f'  [warn] AKShare HK fetch failed: {e}')
        return {}

    def p(v) -> float | None:
        if v is None or v == '' or (isinstance(v, float) and v != v):
            return None
        try:
            return float(str(v).replace(',', ''))
        except:
            return None

    cur = {
        'eps': p(row.get('基本每股收益(元)')),
        'bps': p(row.get('每股净资产(元)')),
        'roe': p(row.get('股东权益回报率(%)')),
        'roa': p(row.get('总资产回报率(%)')),
        'net_margin': p(row.get('销售净利率(%)')),
        'pe': p(row.get('市盈率')),
        'pb': p(row.get('市净率')),
        'revenue': p(row.get('营业总收入')),
        'net_profit': p(row.get('净利润')),
        'revenue_qoq': p(row.get('营业总收入滚动环比增长(%)')),
        'profit_qoq': p(row.get('净利润滚动环比增长(%)')),
        'dividend_yield': p(row.get('股息率TTM(%)')),
        'market_cap': p(row.get('总市值(港元)')),
    }
    name = _hk_stock_name(code)
    return {'code': code, 'market': 'hk_stock', 'latest': cur, 'name': name, 'history': []}


def _hk_stock_name(code: str) -> str:
    try:
        import akshare as ak
        df = ak.stock_hk_spot_em()
        padded = code.zfill(5)
        match = df[df['代码'] == padded]
        if len(match) > 0:
            return str(match.iloc[0]['名称'])
    except:
        pass
    return code


def score_hk_stock(data: dict) -> dict:
    """Score HK stock fundamentals."""
    cur = data.get('latest', {})
    if not cur:
        return {'value': 50, 'quality': 50, 'growth': 50, 'safety': 50, 'total': 50}

    # Value — PE/PB based
    pe = cur.get('pe') or 999
    pb = cur.get('pb') or 99
    pe_score = clamp(100 - pe * 3, 10, 95) if pe and pe > 0 else 50
    pb_score = clamp(100 - pb * 15, 10, 95) if pb and pb > 0 else 50
    val_score = pe_score * 0.6 + pb_score * 0.4

    # Quality — ROE + margin
    roe = cur.get('roe') or 8
    nm = cur.get('net_margin') or 15
    quality_score = clamp(roe * 3 + nm * 0.8, 10, 95)

    # Growth — QoQ momentum
    rev_qoq = cur.get('revenue_qoq') or 0
    profit_qoq = cur.get('profit_qoq') or 0
    growth_score = clamp(50 + rev_qoq * 3 + profit_qoq * 3, 10, 95)

    # Safety — low PE + dividend as buffer
    div_yield = cur.get('dividend_yield') or 0
    safety_score = clamp(50 + div_yield * 10, 10, 95)

    total = val_score * 0.30 + quality_score * 0.25 + growth_score * 0.25 + safety_score * 0.20

    return {
        'value': round(val_score, 1),
        'quality': round(quality_score, 1),
        'growth': round(growth_score, 1),
        'safety': round(safety_score, 1),
        'total': round(total, 1),
        'details': {
            'PE': f'{cur.get("pe","?"):.1f}x' if cur.get('pe') else 'N/A',
            'PB': f'{cur.get("pb","?"):.1f}x' if cur.get('pb') else 'N/A',
            'ROE': f'{cur.get("roe","?"):.1f}%' if cur.get('roe') else 'N/A',
            'net_margin': f'{cur.get("net_margin","?"):.1f}%' if cur.get('net_margin') else 'N/A',
            'div_yield': f'{cur.get("dividend_yield","?"):.2f}%' if cur.get('dividend_yield') else 'N/A',
            'market_cap': f'HKD {cur.get("market_cap","?"):,.0f}' if cur.get('market_cap') else 'N/A',
        }
    }


# ══════════════════════════════════════════════════════════════════════
#  3. CRYPTO FUNDAMENTALS (on-chain + market structure)
# ══════════════════════════════════════════════════════════════════════
def fetch_crypto_fundamentals(symbol: str) -> dict:
    """Fetch crypto on-chain and market structure data from free APIs."""
    s = symbol.upper().strip()
    if s.endswith('USDT'):
        s = s[:-4]
    if s not in ('BTC', 'ETH'):
        print(f'  [warn] On-chain data only available for BTC/ETH currently')
        return {'code': symbol, 'market': 'crypto', 'latest': {}, 'history': []}

    # 1. Blockchain.info (BTC)
    btc_stats = {}
    if s == 'BTC':
        try:
            url = 'https://api.blockchain.info/stats'
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            btc_stats = json.loads(urllib.request.urlopen(req, timeout=15).read())
        except Exception as e:
            print(f'  [warn] Blockchain.info: {e}')

        # Historical hash rate (30d)
        hash_history = []
        try:
            url = 'https://api.blockchain.info/charts/hash-rate?timespan=180days&format=json'
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            data = json.loads(urllib.request.urlopen(req, timeout=15).read())
            hash_history = [{'date': datetime.fromtimestamp(v['x'], tz=timezone.utc).strftime('%Y-%m-%d'),
                             'hash_rate': v['y'] / 1e18} for v in data.get('values', [])]
        except Exception as e:
            print(f'  [warn] Blockchain.info charts: {e}')

    # 2. Binance market structure
    oi = None
    funding = None
    if s in ('BTC', 'ETH'):
        try:
            url = f'https://fapi.binance.com/fapi/v1/openInterest?symbol={s}USDT'
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            oi = float(json.loads(urllib.request.urlopen(req, timeout=10).read())['openInterest'])
        except:
            pass
        try:
            url = f'https://fapi.binance.com/fapi/v1/fundingRate?symbol={s}USDT&limit=1'
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            funding = float(json.loads(urllib.request.urlopen(req, timeout=10).read())[0]['fundingRate'])
        except:
            pass

    latest = {}
    if btc_stats:
        latest = {
            'price': btc_stats.get('market_price_usd'),
            'hash_rate': btc_stats.get('hash_rate', 0) / 1e18,  # EH/s
            'market_cap': btc_stats.get('market_price_usd', 0) * 21000000,  # rough
            'n_transactions': btc_stats.get('n_transactions'),
            'trade_volume_btc': btc_stats.get('trade_volume_btc'),
        }
    if oi:
        latest['open_interest'] = oi
    if funding:
        latest['funding_rate'] = funding * 100  # as %

    return {
        'code': f'{s}USDT',
        'market': 'crypto',
        'latest': latest,
        'hash_history': hash_history,
        'history': [],  # on-chain history not fetched in basic mode
    }


def score_crypto(data: dict) -> dict:
    """Compute 0-100 scores for crypto fundamentals (on-chain + market structure)."""
    cur = data.get('latest', {})
    if not cur:
        return {'value': 50, 'quality': 50, 'growth': 50, 'safety': 50, 'total': 50}

    # ── Value — hash rate vs market cap (NVT-like) ──
    hash_rate = cur.get('hash_rate', 0)
    price = cur.get('price', 0)
    val_score = 50
    if hash_rate > 0 and price > 0:
        # Rough: higher hash/price ratio means network is "cheaper" per unit security
        hr_ratio = hash_rate / (price / 1000)  # EH per $1K
        # Typical range: 10-50. Higher = better value
        val_score = clamp(hr_ratio * 2.5, 15, 90)

    # ── Quality — network activity ──
    n_tx = cur.get('n_transactions') or 300000
    tx_score = clamp(n_tx / 5000, 20, 90)  # 300K → ~60

    # ── Growth — hash rate trend (last 30d vs 90d ago) ──
    hash_hist = data.get('hash_history', [])
    growth_score = 50
    if len(hash_hist) >= 30:
        recent = sum(h['hash_rate'] for h in hash_hist[-10:]) / 10
        older = sum(h['hash_rate'] for h in hash_hist[:10]) / 10 if len(hash_hist) >= 30 else recent
        if older > 0:
            growth_pct = (recent / older - 1) * 100
            growth_score = clamp(50 + growth_pct * 3, 15, 90)

    quality_score = clamp(tx_score * 0.5 + growth_score * 0.5, 15, 90)

    # ── Safety — funding rate health ──
    funding = cur.get('funding_rate', 0)
    safety_score = 50
    if funding is not None:
        # Funding near 0.01% = neutral/healthy. Extreme positive → overheating
        abs_fr = abs(funding)
        if abs_fr < 0.01:
            safety_score = 75
        elif abs_fr < 0.05:
            safety_score = 55
        elif abs_fr < 0.1:
            safety_score = 35
        else:
            safety_score = 15

    total = val_score * 0.30 + quality_score * 0.25 + growth_score * 0.25 + safety_score * 0.20

    return {
        'value': round(val_score, 1),
        'quality': round(quality_score, 1),
        'growth': round(growth_score, 1),
        'safety': round(safety_score, 1),
        'total': round(total, 1),
        'details': {
            'hash_rate': f'{hash_rate:.0f} EH/s' if hash_rate else 'N/A',
            'price': f'${price:,.0f}' if price else 'N/A',
            'daily_tx': f'{n_tx:,}' if n_tx else 'N/A',
            'funding_rate': f'{funding:.4f}%' if funding else 'N/A',
            'open_interest': f'{cur.get("open_interest","?"):,.0f} USDT' if cur.get('open_interest') else 'N/A',
        }
    }


# ══════════════════════════════════════════════════════════════════════
#  4. CHINESE FUTURES FUNDAMENTALS (basis, inventory, position, term structure)
# ══════════════════════════════════════════════════════════════════════
def fetch_cn_futures_fundamentals(symbol: str) -> dict:
    """Fetch Chinese futures fundamental data via AKShare.

    Dimensions: spot-futures basis, warehouse inventory, position concentration, term structure.
    """
    try:
        import akshare as ak
    except ImportError:
        return {'code': symbol, 'market': 'cn_future', 'latest': {}, 'history': []}

    from data_fetcher import CN_FUTURES

    s = symbol.upper().strip()
    name = CN_FUTURES.get(s, s)
    # Use last trading day (weekday, not future)
    today = datetime.now()
    while today.weekday() >= 5:  # Saturday=5, Sunday=6
        today = today.replace(day=today.day - 1)
    date_str = today.strftime('%Y%m%d')
    latest = {}

    # 1. Basis: spot vs dominant contract
    try:
        df = ak.futures_spot_price(date=date_str, vars_list=[s])
        if len(df) > 0:
            row = df.iloc[0]
            latest['spot_price'] = float(row.get('spot_price', 0) or 0)
            latest['futures_price'] = float(row.get('dominant_contract_price', 0) or 0)
            latest['dom_basis'] = float(row.get('dom_basis', 0) or 0)
            latest['dom_basis_rate'] = float(row.get('dom_basis_rate', 0) or 0)
            latest['near_basis'] = float(row.get('near_basis', 0) or 0)
            latest['dominant_contract'] = str(row.get('dominant_contract', ''))
    except Exception as e:
        print(f'  [warn] futures_spot_price {s}: {e}')

    # 2. Position concentration (long/short ratio)
    try:
        pos_data = ak.futures_dce_position_rank(date=date_str, vars_list=[s])
        if isinstance(pos_data, dict) and s in pos_data:
            pos_df = pos_data[s]
            if len(pos_df) > 0:
                # Sum top-5 long vs short positions
                longs = pos_df.head(5)['long_position'].sum() if 'long_position' in pos_df.columns else 0
                shorts = pos_df.head(5)['short_position'].sum() if 'short_position' in pos_df.columns else 0
                if shorts > 0:
                    latest['ls_ratio'] = float(longs / shorts)
    except Exception as e:
        pass  # not all exchanges provide position data

    # 3. Exchange inventory
    try:
        inv_df = ak.futures_shfe_warehouse_receipt(date=date_str)
        if isinstance(inv_df, dict):
            for commodity, qty in inv_df.items():
                if s.upper() in commodity.upper() or commodity.upper() in s.upper():
                    latest['warehouse_receipt'] = float(qty) if qty else 0
                    break
    except:
        pass

    return {
        'code': symbol,
        'market': 'cn_future',
        'name': name,
        'latest': latest,
        'history': [],
    }


def score_cn_future(data: dict) -> dict:
    """Score Chinese futures fundamentals on 4 dimensions.

    Value  → Basis (backwardation = bullish)
    Quality → Inventory tightness
    Growth  → Position structure (commercials vs specs)
    Safety  → Term structure health
    """
    cur = data.get('latest', {})
    if not cur:
        return {'value': 50, 'quality': 50, 'growth': 50, 'safety': 50, 'total': 50}

    # ── Value (30%): Basis — spot vs futures ──
    dom_basis_rate = cur.get('dom_basis_rate', 0) or 0
    near_basis = cur.get('near_basis', 0) or 0
    # Backwardation (spot > futures, negative basis) = tight supply = bullish
    # Scale: -5% basis → 90, +5% basis (contango) → 10
    val_score = clamp(50 - dom_basis_rate * 800, 10, 90)

    # ── Quality (25%): Inventory tightness ──
    wr = cur.get('warehouse_receipt', 0)
    quality_score = 50
    if wr > 0:
        # Low warehouse receipts relative to typical = tight
        # Unable to compare historically here, use neutral with note
        quality_score = 50
    # If basis is strongly backward → tight supply → higher quality
    if near_basis < -20:
        quality_score = min(quality_score + 15, 90)
    elif near_basis > 20:
        quality_score = max(quality_score - 10, 15)

    # ── Growth (25%): Position structure ──
    ls_ratio = cur.get('ls_ratio', 0)
    growth_score = 50
    if ls_ratio > 0:
        # L/S > 1.2 = longs dominating → bullish momentum
        growth_score = clamp(50 + (ls_ratio - 1.0) * 50, 15, 90)

    # ── Safety (20%): Term structure ──
    # Near-month basis vs dominant-month basis
    near = cur.get('near_basis', 0) or 0
    dom = cur.get('dom_basis', 0) or 0
    safety_score = 50
    if abs(near) > 0.01:
        # Near-month more backward than far-month = healthy backwardation
        # Near-month more contango = oversupply concern
        spread = near - dom
        safety_score = clamp(50 - spread / abs(near) * 15 if abs(near) > 1 else 50, 15, 85)

    total = val_score * 0.30 + quality_score * 0.25 + growth_score * 0.25 + safety_score * 0.20

    details = {
        'spot_price': f'{cur.get("spot_price","?"):,.0f}' if cur.get('spot_price') else 'N/A',
        'futures_price': f'{cur.get("futures_price","?"):,.0f}' if cur.get('futures_price') else 'N/A',
        'basis': f'{cur.get("dom_basis","?"):,.0f} ({cur.get("dom_basis_rate","?"):.2%})' if cur.get('dom_basis') else 'N/A',
        'contract': cur.get('dominant_contract', 'N/A'),
    }
    if cur.get('ls_ratio'):
        details['L_S_ratio'] = f'{cur["ls_ratio"]:.2f}'
    if cur.get('warehouse_receipt'):
        details['warehouse'] = f'{cur["warehouse_receipt"]:,.0f} lots'

    return {
        'value': round(val_score, 1),
        'quality': round(quality_score, 1),
        'growth': round(growth_score, 1),
        'safety': round(safety_score, 1),
        'total': round(total, 1),
        'details': details,
    }


# ══════════════════════════════════════════════════════════════════════
#  UNIFIED ENTRY POINT
# ══════════════════════════════════════════════════════════════════════
def detect_market(symbol: str) -> str:
    """Classify symbol to market type."""
    s = symbol.upper().strip()
    if s.isdigit() and len(s) == 6:
        return 'a_share'
    if s.isdigit() and 1 <= len(s) <= 5:
        return 'hk_stock'
    if any(s.endswith(suf) for suf in ('USDT', 'USD', 'BUSD')):
        return 'crypto'
    if s in ('BTC', 'ETH'):
        return 'crypto'
    # Chinese index futures → macro
    if s in ('IF', 'IC', 'IH', 'IM'):
        return 'cn_index'
    # US indices / futures → macro
    if s in ('^GSPC', '^IXIC', '^DJI', 'ES=F', 'NQ=F', 'YM=F', 'SPX', 'NDX'):
        return 'us_index'
    # Other Chinese futures
    from data_fetcher import CN_FUTURES
    if s.isalpha() and 1 <= len(s) <= 3 and s in CN_FUTURES:
        return 'cn_future'
    # Default: US stock
    return 'us_stock'


def analyze(symbol: str) -> dict:
    """Main entry: fetch + score + return structured result."""
    market = detect_market(symbol)

    print(f'=== Fundamental Analysis: {symbol} ({market}) ===')

    if market == 'a_share':
        data = fetch_a_share_fundamentals(symbol)
        scores = score_a_share(data)
    elif market == 'hk_stock':
        data = fetch_hk_stock_fundamentals(symbol)
        scores = score_hk_stock(data)
    elif market == 'us_stock':
        data = fetch_us_stock_fundamentals(symbol)
        scores = score_us_stock(data)
    elif market == 'crypto':
        data = fetch_crypto_fundamentals(symbol)
        scores = score_crypto(data)
    elif market == 'cn_future':
        data = fetch_cn_futures_fundamentals(symbol)
        scores = score_cn_future(data)
    elif market in ('cn_index', 'us_index'):
        from macro_fundamental import analyze_macro
        macro_result = analyze_macro(symbol)
        if 'error' in macro_result:
            return {'symbol': symbol, 'market': market, 'error': macro_result['error']}
        return macro_result
    else:
        return {'symbol': symbol, 'market': market,
                'error': f'Unknown market type: {market}'}

    result = {
        'symbol': symbol,
        'market': market,
        'name': data.get('name', symbol),
        'date': datetime.now().strftime('%Y-%m-%d'),
        'scores': scores,
    }
    return result


def print_report(result: dict):
    """Pretty-print the fundamental report."""
    sym = result['symbol']
    name = result.get('name', sym)
    market = result['market']
    scores = result.get('scores', {})

    if 'error' in result:
        print(f'\n  {result["error"]}')
        return

    total = scores.get('total', 50)
    if market == 'cn_future':
        verdict = '🟢 BULLISH STRUCTURE' if total >= 65 else '🔴 BEARISH STRUCTURE' if total < 35 else '⚪ NEUTRAL STRUCTURE'
    else:
        verdict = '🟢 UNDERVALUED / STRONG' if total >= 65 else '🔴 OVERVALUED / WEAK' if total < 35 else '⚪ FAIR / NEUTRAL'

    print(f'\n{"="*60}')
    print(f'  {name} ({sym}) — Fundamental Scorecard')
    print(f'  Market: {market} | Date: {result["date"]}')
    print(f'{"="*60}')
    print(f'\n  Overall: {total:.0f}/100  {verdict}')
    print(f'\n  {"Dimension":20s} {"Score":>6s}  {"Weight":>6s}')
    print(f'  {"-"*20} {"-"*6}  {"-"*6}')
    for dim, weight in [('value', 0.30), ('quality', 0.25), ('growth', 0.25), ('safety', 0.20)]:
        s = scores.get(dim, 50)
        bar = '█' * int(s / 5) + '░' * (20 - int(s / 5))
        print(f'  {dim.capitalize():20s} {s:5.1f}  {weight*100:5.0f}%  {bar}')

    if 'details' in scores:
        print(f'\n  {"─"*50}')
        print(f'  Key Metrics:')
        for k, v in scores['details'].items():
            print(f'    {k:20s}: {v}')

    print(f'\n  ⚠️  Disclaimer: Research only. Not financial advice.')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('Usage: python fundamental_engine.py <SYMBOL> [--json]')
        print('  SYMBOL: 600519 (A-share), AAPL (US stock), BTCUSDT (crypto)')
        sys.exit(1)

    sym = sys.argv[1]
    result = analyze(sym)

    if '--json' in sys.argv:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_report(result)
