#!/usr/bin/env python3
"""Sector Heat Module — 同花顺概念/行业板块热度分析.

Usage:
    python sector_heat.py              # Show top 10 hot concepts + industries
    python sector_heat.py 人工智能     # Show history of a specific concept index
    python sector_heat.py --belongs 600519  # Show which sectors a stock belongs to

Data: East Money push2 API (direct HTTP, no akshare — Referer header required).
"""
import sys, json, time, os, urllib.request
from datetime import datetime

EM_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': 'https://quote.eastmoney.com/',
}

def _em_get(url: str, params: dict = None) -> dict:
    """Call East Money push2 API with required Referer header."""
    if params:
        qs = '&'.join(f'{k}={v}' for k, v in params.items())
        url = f'{url}?{qs}'
    req = urllib.request.Request(url, headers=EM_HEADERS)
    raw = urllib.request.urlopen(req, timeout=10).read()
    return json.loads(raw)


def fetch_concept_spot(top_n: int = 10) -> list[dict]:
    """Fetch real-time concept board rankings from East Money (direct HTTP)."""
    try:
        data = _em_get('https://push2.eastmoney.com/api/qt/clist/get', {
            'pn': '1', 'pz': str(top_n), 'po': '1', 'np': '1',
            'fltt': '2', 'invt': '2', 'fid': 'f3',
            'fs': 'm:90+t:3',  # concept boards
            'fields': 'f2,f3,f4,f8,f12,f14,f20,f62',
        })
        items = data.get('data', {}).get('diff', [])
        results = []
        for item in items:
            results.append({
                'name': str(item.get('f14', '')),
                'code': str(item.get('f12', '')),
                'change_pct': float(item.get('f3', 0) or 0),
                'net_flow': float(item.get('f62', 0) or 0),
                'volume': float(item.get('f20', 0) or 0),
            })
        return results
    except Exception as e:
        print(f'  [warn] concept_spot: {e}')
        return []


def fetch_industry_spot(top_n: int = 10) -> list[dict]:
    """Fetch real-time industry board rankings (direct HTTP)."""
    try:
        data = _em_get('https://push2.eastmoney.com/api/qt/clist/get', {
            'pn': '1', 'pz': str(top_n), 'po': '1', 'np': '1',
            'fltt': '2', 'invt': '2', 'fid': 'f3',
            'fs': 'm:90+t:2',  # industry boards
            'fields': 'f2,f3,f4,f8,f12,f14,f20,f62',
        })
        items = data.get('data', {}).get('diff', [])
        results = []
        for item in items:
            results.append({
                'name': str(item.get('f14', '')),
                'code': str(item.get('f12', '')),
                'change_pct': float(item.get('f3', 0) or 0),
                'net_flow': float(item.get('f62', 0) or 0),
            })
        return results
    except Exception as e:
        print(f'  [warn] industry_spot: {e}')
        return []


def fetch_concept_history(name: str, days: int = 60) -> list[dict]:
    """Fetch historical data for a concept index."""
    try:
        import akshare as ak
        df = ak.stock_board_concept_index_ths(symbol=name)
        if df is None or len(df) == 0:
            return []
        df = df.tail(days)
        return [{'date': str(r['日期'])[:10], 'close': float(r['收盘价']),
                 'volume': float(r['成交量'])} for _, r in df.iterrows() if r.get('收盘价')]
    except Exception as e:
        print(f'  [warn] concept_history({name}): {e}')
        return []


def fetch_stock_concepts(code: str) -> list[str]:
    """Fetch which concept boards a stock belongs to."""
    try:
        import akshare as ak
        df = ak.stock_board_concept_name_em()
        if df is None or len(df) == 0:
            return []
        # Filter concepts containing this stock (approximate)
        # This is slow — for production, use the stock-specific API
        return []
    except Exception as e:
        print(f'  [warn] stock_concepts: {e}')
        return []


def print_heat_report():
    """Print a formatted sector heat report."""
    print(f'\n{"="*60}')
    print(f'  🔥 同花顺板块热度 — {datetime.now().strftime("%Y-%m-%d %H:%M")}')
    print(f'{"="*60}')

    # Top concepts
    concepts = fetch_concept_spot(8)
    if concepts:
        print(f'\n  📈 概念板块 TOP 8:')
        print(f'  {"名称":12s} {"涨跌幅":>8s}  {"主力净流入":>12s}')
        print(f'  {"-"*12} {"-"*8}  {"-"*12}')
        for c in concepts:
            arrow = '🔴' if c['change_pct'] < 0 else '🟢'
            flow_str = f'{c["net_flow"]/1e8:+.1f}亿' if abs(c['net_flow']) > 1e7 else f'{c["net_flow"]/1e4:+.0f}万'
            print(f'  {c["name"]:12s} {arrow} {c["change_pct"]:+6.2f}%  {flow_str:>12s}')

    # Top industries
    industries = fetch_industry_spot(8)
    if industries:
        print(f'\n  📊 行业板块 TOP 8:')
        print(f'  {"名称":12s} {"涨跌幅":>8s}  {"主力净流入":>12s}')
        print(f'  {"-"*12} {"-"*8}  {"-"*12}')
        for ind in industries:
            arrow = '🔴' if ind['change_pct'] < 0 else '🟢'
            flow_str = f'{ind["net_flow"]/1e8:+.1f}亿' if abs(ind['net_flow']) > 1e7 else f'{ind["net_flow"]/1e4:+.0f}万'
            print(f'  {ind["name"]:12s} {arrow} {ind["change_pct"]:+6.2f}%  {flow_str:>12s}')

    print(f'\n  ⚠️  数据来源：东方财富 | 仅供参考')


def print_concept_trend(name: str):
    """Print trend summary for a specific concept."""
    history = fetch_concept_history(name, 60)
    if not history:
        print(f'  No data for concept: {name}')
        return

    closes = [h['close'] for h in history]
    current = closes[-1]
    ma20 = sum(closes[-20:]) / min(20, len(closes[-20:]))
    change_5d = (closes[-1] / closes[-5] - 1) * 100 if len(closes) >= 5 else 0
    change_20d = (closes[-1] / closes[-20] - 1) * 100 if len(closes) >= 20 else 0

    print(f'\n{"="*60}')
    print(f'  📈 {name} 概念指数 — 近60日走势')
    print(f'{"="*60}')
    print(f'  最新: {current:.2f}')
    print(f'  MA20: {ma20:.2f}  ({"上方" if current > ma20 else "下方"})')
    print(f'  5日涨跌: {change_5d:+.1f}%')
    print(f'  20日涨跌: {change_20d:+.1f}%')
    print(f'  趋势: {"🟢 多头" if current > ma20 and change_5d > 0 else "🔴 偏弱" if current < ma20 else "⚪ 震荡"}')


if __name__ == '__main__':
    # Save cache for sandbox (with throttle between API calls)
    cache_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'sector_heat_cache.json')
    concepts = fetch_concept_spot(8)
    time.sleep(1.5)  # East Money rate limit protection
    industries = fetch_industry_spot(8)
    report = {
        'updated': datetime.now().isoformat(),
        'concepts': concepts,
        'industries': industries,
    }
    with open(cache_file, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f'  💾 缓存已写入 {cache_file}')

    if len(sys.argv) > 1:
        arg = sys.argv[1]
        if arg == '--belongs' and len(sys.argv) > 2:
            concepts = fetch_stock_concepts(sys.argv[2])
            print(f'股票 {sys.argv[2]} 所属概念: {concepts}')
        else:
            print_concept_trend(arg)
    else:
        print_heat_report()
