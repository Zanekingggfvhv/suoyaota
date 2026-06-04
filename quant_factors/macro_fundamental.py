#!/usr/bin/env python3
"""Macro-driven fundamental engine for stock indices and index futures.

Covers:
    - China: IF/IC/IH/IM (沪深300/中证500/上证50/中证1000 futures)
    - US:    ^GSPC (S&P 500), ^IXIC (Nasdaq), ES/NQ (futures)

Four macro dimensions (replacing stock fundamentals):
    Value  → Index PE percentile (low PE = cheap = high score)
    Rates  → Bond yield direction (falling yields = easing = bullish)
    Growth → CPI + PMI composite (goldilocks = moderate inflation + expanding economy)
    Risk   → VIX (US) / CN-US spread (China)

Data sources: AKShare + Yahoo Finance + existing macro_daily.json
"""
import json, time, urllib.request
from datetime import datetime, timezone


def clamp(v: float, lo: float = 0, hi: float = 100) -> float:
    return max(lo, min(hi, v))


# ══════════════════════════════════════════════════════════════════════
#  CHINA INDEX / FUTURES (IF, IC, IH, IM)
# ══════════════════════════════════════════════════════════════════════
def fetch_cn_macro() -> dict:
    """Fetch China macro indicators: bond yield, CPI, PMI."""
    result = {}

    # 1. China 10Y bond yield
    try:
        import akshare as ak
        df = ak.bond_china_yield()
        # Filter for 国债 curve, latest row
        gz = df[df['曲线名称'].str.contains('国债', na=False)]
        if len(gz) > 0:
            latest = gz.sort_values('日期').iloc[-1]
            result['cn_10y'] = float(latest.get('10年', 0) or 0)
            result['cn_2y'] = float(latest.get('1年', 0) or 0)  # proxy for short end
    except Exception as e:
        print(f'  [warn] CN bond yield: {e}')

    # 2. CPI
    try:
        import akshare as ak
        df = ak.macro_china_cpi_yearly()
        latest = df.dropna(subset=['今值']).iloc[-1]
        result['cn_cpi'] = float(latest['今值'])
    except Exception as e:
        print(f'  [warn] CN CPI: {e}')

    # 3. PMI
    try:
        import akshare as ak
        df = ak.macro_china_pmi_yearly()
        latest = df.dropna(subset=['今值']).iloc[-1]
        result['cn_pmi'] = float(latest['今值'])
    except Exception as e:
        print(f'  [warn] CN PMI: {e}')

    return result


def fetch_cn_index_pe(index_name: str) -> dict:
    """Fetch index PE/PB and percentile. index_name: '沪深300', '上证50', etc."""
    result = {}
    try:
        import akshare as ak
        # Use stock_index_pe_lg for index PE data
        df = ak.stock_index_pe_lg(symbol=index_name)
        if df is not None and len(df) > 0:
            latest = df.iloc[-1]
            result['pe'] = float(latest.get('滚动市盈率', 0) or 0)
            # Compute percentile from history
            pe_vals = [float(r.get('滚动市盈率', 0) or 0) for _, r in df.iterrows()
                       if float(r.get('滚动市盈率', 0) or 0) > 0]
            if pe_vals and result.get('pe', 0) > 0:
                rank = sum(1 for v in pe_vals if v <= result['pe']) / len(pe_vals)
                result['pe_pctile'] = round(rank * 100, 1)
    except Exception as e:
        print(f'  [warn] CN index PE ({index_name}): {type(e).__name__}')

    return result


def score_cn_index(macro: dict, pe_data: dict) -> dict:
    """Score China index/index futures on macro dimensions."""
    # ── Value (30%): PE percentile ──
    pe_pct = pe_data.get('pe_pctile', 50)
    val_score = clamp(100 - pe_pct, 10, 95)

    # ── Rates (25%): 10Y yield direction ──
    # We only have current yield, not trend. Use level: < 2.5% = expansionary, > 3.5% = tight
    cn_10y = macro.get('cn_10y', 2.8)
    if cn_10y < 2.0:
        rate_score = 85
    elif cn_10y < 2.5:
        rate_score = 70
    elif cn_10y < 3.0:
        rate_score = 55
    elif cn_10y < 3.5:
        rate_score = 40
    else:
        rate_score = 20

    # ── Growth (25%): CPI + PMI composite ──
    cpi = macro.get('cn_cpi') if macro.get('cn_cpi') is not None else 1.0
    pmi = macro.get('cn_pmi') if macro.get('cn_pmi') is not None else 50
    # Goldilocks: CPI 1-3% + PMI > 50 = best
    cpi_score = clamp(60 - abs(cpi - 2.0) * 15, 10, 90)
    pmi_score = clamp(pmi * 1.5, 10, 90)
    growth_score = cpi_score * 0.4 + pmi_score * 0.6

    # ── Risk (20%): CN-US spread + PMI ──
    # Narrowing spread = capital returning to China (less pressure)
    # PMI < 50 adds risk
    risk_score = 50
    if pmi >= 50:
        risk_score = min(65, 50 + (pmi - 50) * 2)
    else:
        risk_score = max(25, 50 + (pmi - 50) * 3)

    total = val_score * 0.30 + rate_score * 0.25 + growth_score * 0.25 + risk_score * 0.20

    return {
        'value': round(val_score, 1),
        'quality': round(rate_score, 1),
        'growth': round(growth_score, 1),
        'safety': round(risk_score, 1),
        'total': round(total, 1),
        'details': {
            'PE': f'{pe_data.get("pe","?")} (分位 {pe_data.get("pe_pctile","?")}%)',
            '10Y_yield': f'{macro.get("cn_10y","?"):.2f}%' if macro.get('cn_10y') else 'N/A',
            'CPI': f'{macro.get("cn_cpi","?"):.1f}%' if macro.get('cn_cpi') is not None else 'N/A',
            'PMI': f'{macro.get("cn_pmi","?"):.1f}' if macro.get('cn_pmi') else 'N/A',
        }
    }


# ══════════════════════════════════════════════════════════════════════
#  US INDEX / FUTURES (^GSPC, ^IXIC, ES, NQ)
# ══════════════════════════════════════════════════════════════════════
def fetch_us_macro() -> dict:
    """Fetch US macro indicators: CPI, VIX, 10Y yield (from macro_daily.json)."""
    result = {}

    # 1. US CPI
    try:
        import akshare as ak
        df = ak.macro_usa_cpi_yoy()
        latest = df.dropna(subset=['现值']).iloc[-1]
        result['us_cpi'] = float(latest['现值'])
    except Exception as e:
        print(f'  [warn] US CPI: {e}')

    # 2. VIX
    try:
        url = 'https://query1.finance.yahoo.com/v8/finance/chart/%5EVIX?period1=1700000000&period2=2000000000&interval=1d'
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        data = json.loads(urllib.request.urlopen(req, timeout=10).read())
        closes = [c for c in data['chart']['result'][0]['indicators']['quote'][0]['close'] if c is not None]
        if closes:
            result['vix'] = closes[-1]
    except Exception as e:
        print(f'  [warn] VIX: {e}')

    return result


def score_us_index(macro: dict) -> dict:
    """Score US index/index futures on macro dimensions."""
    # ── Value (30%): VIX as fear proxy (low VIX = complacency, but high VIX = opportunity) ──
    vix = macro.get('vix', 20)
    if vix < 15:
        val_score = 35  # expensive — complacency
    elif vix < 20:
        val_score = 55
    elif vix < 30:
        val_score = 75  # cheap — fear
    else:
        val_score = 90  # extreme fear = deep value

    # ── Rates (25%): CPI trend — falling CPI = rate cut hopes ──
    cpi = macro.get('us_cpi', 3.0)
    if cpi < 2.0:
        rate_score = 90  # disinflation → cuts
    elif cpi < 3.0:
        rate_score = 70
    elif cpi < 4.0:
        rate_score = 50
    elif cpi < 5.0:
        rate_score = 30
    else:
        rate_score = 15  # high inflation = hawkish

    # ── Growth (25%): CPI stability ──
    # Moderate inflation (2-3%) = healthy economy
    growth_score = clamp(70 - abs(cpi - 2.5) * 20, 10, 90)

    # ── Risk (20%): VIX level ──
    if vix < 15:
        risk_score = 75  # calm
    elif vix < 20:
        risk_score = 60
    elif vix < 25:
        risk_score = 40
    elif vix < 35:
        risk_score = 25
    else:
        risk_score = 10  # panic

    total = val_score * 0.30 + rate_score * 0.25 + growth_score * 0.25 + risk_score * 0.20

    return {
        'value': round(val_score, 1),
        'quality': round(rate_score, 1),
        'growth': round(growth_score, 1),
        'safety': round(risk_score, 1),
        'total': round(total, 1),
        'details': {
            'VIX': f'{macro.get("vix","?"):.2f}' if macro.get('vix') else 'N/A',
            'CPI_YoY': f'{macro.get("us_cpi","?"):.1f}%' if macro.get('us_cpi') else 'N/A',
        }
    }


# ══════════════════════════════════════════════════════════════════════
#  INDEX NAME MAPPING
# ══════════════════════════════════════════════════════════════════════
CN_INDEX_FUTURES = {'IF': '沪深300', 'IC': '中证500', 'IH': '上证50', 'IM': '中证1000'}

US_INDEX_SYMBOLS = {'^GSPC', '^IXIC', '^DJI', 'ES=F', 'NQ=F', 'YM=F'}


def is_cn_index(symbol: str) -> bool:
    return symbol.upper().strip() in CN_INDEX_FUTURES


def is_us_index(symbol: str) -> bool:
    s = symbol.upper().strip()
    return s in US_INDEX_SYMBOLS or s in ('SPX', 'NDX')


def cn_index_name(symbol: str) -> str:
    return CN_INDEX_FUTURES.get(symbol.upper().strip(), symbol)


def analyze_macro(symbol: str) -> dict:
    """Main entry for macro-driven index analysis."""
    s = symbol.upper().strip()

    if is_cn_index(s):
        name = cn_index_name(s)
        macro = fetch_cn_macro()
        pe_data = fetch_cn_index_pe(name)
        scores = score_cn_index(macro, pe_data)
        market = 'cn_index'
    elif is_us_index(s):
        macro = fetch_us_macro()
        scores = score_us_index(macro)
        market = 'us_index'
        name = 'S&P 500' if s in ('^GSPC', 'ES=F', 'SPX') else \
               'Nasdaq' if s in ('^IXIC', 'NQ=F', 'NDX') else \
               'Dow' if s in ('^DJI', 'YM=F') else s
    else:
        return {'error': f'{s} is not a supported index/index future'}

    return {
        'symbol': symbol,
        'market': market,
        'name': name,
        'date': datetime.now().strftime('%Y-%m-%d'),
        'scores': scores,
    }


# ── CLI ───────────────────────────────────────────────────────────────
if __name__ == '__main__':
    import sys
    sym = sys.argv[1] if len(sys.argv) > 1 else 'IF'
    result = analyze_macro(sym)
    if 'error' in result:
        print(f'Error: {result["error"]}')
        sys.exit(1)

    scores = result['scores']
    total = scores['total']
    verdict = '🟢 BULLISH' if total >= 65 else '🔴 BEARISH' if total < 35 else '⚪ NEUTRAL'

    print(f'\n{"="*60}')
    print(f'  {result["name"]} ({result["symbol"]}) — Macro Scorecard')
    print(f'  Market: {result["market"]} | Date: {result["date"]}')
    print(f'{"="*60}')
    print(f'\n  Overall: {total:.0f}/100  {verdict}')
    print(f'\n  {"Dimension":20s} {"Score":>6s}  {"Weight":>6s}')
    print(f'  {"-"*20} {"-"*6}  {"-"*6}')

    labels = ['Value', 'Rates', 'Growth', 'Risk'] if result['market'] == 'us_index' else ['Value', 'Rates', 'Growth', 'Risk']
    for i, (dim, weight) in enumerate(zip(['value', 'quality', 'growth', 'safety'], [0.30, 0.25, 0.25, 0.20])):
        s = scores.get(dim, 50)
        bar = '█' * int(s / 5) + '░' * (20 - int(s / 5))
        label = labels[i]
        print(f'  {label:20s} {s:5.1f}  {weight*100:5.0f}%  {bar}')

    if 'details' in scores:
        print(f'\n  {"─"*50}')
        print(f'  Key Metrics:')
        for k, v in scores['details'].items():
            print(f'    {k:15s}: {v}')

    print(f'\n  ⚠️  Disclaimer: Research only. Not financial advice.')
