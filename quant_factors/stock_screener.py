#!/usr/bin/env python3
"""Stock Screener — 同花顺i问财多因子条件选股.

Usage:
    python stock_screener.py "ROE>15%;PE<20;市值>100亿"
    python stock_screener.py --template value      # 低估值组合
    python stock_screener.py --template growth     # 高成长组合
    python stock_screener.py --template breakout   # 技术突破组合
"""
import sys, json, urllib.request, urllib.parse, re
from datetime import datetime

# Preset screening templates
TEMPLATES = {
    'value': {
        'query': '市盈率<15;市净率<2;股息率>2%;净资产收益率>10%;剔除ST;剔除新股;非科创板',
        'desc': '低估值高股息组合 — PE<15, PB<2, 股息率>2%, ROE>10%',
    },
    'growth': {
        'query': '营业收入同比增长率>20%;净利润同比增长率>30%;净资产收益率>15%;总市值>100亿;剔除ST',
        'desc': '高成长组合 — 营收增速>20%, 利润增速>30%, ROE>15%, 市值>100亿',
    },
    'quality': {
        'query': '净资产收益率>20%;毛利率>40%;净利率>15%;资产负债率<50%;总市值>200亿;剔除ST',
        'desc': '高质量组合 — ROE>20%, 毛利率>40%, 净利率>15%, 负债率<50%',
    },
    'breakout': {
        'query': '突破年线;近5日涨幅>5%;成交量放量;总市值>50亿;非ST',
        'desc': '技术突破组合 — 突破年线 + 5日涨幅>5% + 放量',
    },
    'oversold': {
        'query': 'RSI<30;近20日跌幅>15%;总市值>50亿;非ST',
        'desc': '超跌反弹组合 — RSI<30 + 20日跌幅>15%',
    },
    'dividend': {
        'query': '股息率>3%;近3年分红率>30%;市盈率<20;总市值>100亿;非ST',
        'desc': '高股息组合 — 股息率>3%, 持续分红, PE<20',
    },
}


def search_iwencai(query: str, top_n: int = 20) -> list[dict]:
    """Query iwencai (同花顺i问财) and return matching stocks.

    Uses the public iwencai HTTP API. Results are parsed from the JSON response.
    """
    try:
        # iwencai search API
        url = 'http://www.iwencai.com/stockpick/search'
        params = {
            'typed': '1',
            'preParams': '',
            'ts': '1',
            'f': '1',
            'qs': '1',
            'selfsectsn': '',
            'querytype': 'stock',
            'searchfilter': '',
            'tid': 'stockpick',
            'w': query,
        }
        # URL encode and build
        qs = urllib.parse.urlencode(params)
        full_url = f'{url}?{qs}'

        req = urllib.request.Request(full_url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Referer': 'http://www.iwencai.com/',
        })
        resp = urllib.request.urlopen(req, timeout=15)
        html = resp.read().decode('utf-8', errors='ignore')

        # Try to extract JSON data embedded in the page
        # iwencai embeds result data in a script tag or returns JSON
        results = []

        # Pattern 1: try parsing as JSON first
        try:
            data = json.loads(html)
            if 'answer' in data:
                stocks = data['answer'][0].get('txt', [])
                for s in stocks[:top_n]:
                    results.append({
                        'code': s.get('code', ''),
                        'name': s.get('name', ''),
                        'info': s.get('info', ''),
                    })
                return results
        except json.JSONDecodeError:
            pass

        # Pattern 2: extract from embedded data in <script>
        pattern = r'"stock"\s*:\s*\[(.*?)\]'
        match = re.search(pattern, html, re.DOTALL)
        if match:
            try:
                stock_data = json.loads(f'[{match.group(1)}]')
                for s in stock_data[:top_n]:
                    results.append({
                        'code': s.get('code', '')[:6],
                        'name': s.get('name', ''),
                        'info': str(s.get('info', s.get('fullCode', ''))),
                    })
            except json.JSONDecodeError:
                pass

        return results
    except Exception as e:
        print(f'  [warn] iwencai search failed: {e}')
        return []


def search_via_akshare(query: str, top_n: int = 20) -> list[dict]:
    """Fallback: use AKShare's stock screening functions to approximate iwencai queries.

    Parses the Chinese query into AKShare function calls.
    """
    results = []

    # Parse simple conditions from Chinese query
    conditions = _parse_query(query)

    try:
        import akshare as ak
        # Get all A-shares with basic info
        df = ak.stock_zh_a_spot_em()
        if df is None or len(df) == 0:
            return []

        # Apply filters
        mask = pd.Series(True, index=df.index)
        for cond in conditions:
            col, op, val = cond
            if col in df.columns:
                if op == '>':
                    mask &= df[col] > val
                elif op == '<':
                    mask &= df[col] < val
                elif op == '>=':
                    mask &= df[col] >= val

        filtered = df[mask].head(top_n)
        for _, row in filtered.iterrows():
            results.append({
                'code': str(row.get('代码', '')),
                'name': str(row.get('名称', '')),
                'price': float(row.get('最新价', 0) or 0),
                'change_pct': float(row.get('涨跌幅', 0) or 0),
                'volume': float(row.get('成交量', 0) or 0),
                'market_cap': float(row.get('总市值', 0) or 0),
            })
    except Exception as e:
        print(f'  [warn] akshare screen: {e}')

    return results


def _parse_query(query: str) -> list[tuple]:
    """Parse a Chinese query string into filter conditions."""
    # Simple pattern matching for common conditions
    import pandas as pd
    conditions = []
    # PE<20
    m = re.search(r'(?:市盈率|PE)\s*[<＜]\s*(\d+)', query)
    if m:
        conditions.append(('市盈率-动态', '<', float(m.group(1))))
    # 市值>100亿
    m = re.search(r'(?:市值|总市值)\s*[>＞]\s*(\d+)\s*亿', query)
    if m:
        conditions.append(('总市值', '>', float(m.group(1)) * 1e8))
    return conditions


def print_screen_results(results: list[dict], query: str):
    """Print formatted screening results."""
    print(f'\n{"="*60}')
    print(f'  🔍 i问财选股: {query[:50]}')
    print(f'  {datetime.now().strftime("%Y-%m-%d %H:%M")}')
    print(f'{"="*60}')

    if not results:
        print(f'\n  No results found. Try broader conditions.')
        return

    print(f'\n  Found {len(results)} matches:')
    for i, r in enumerate(results[:15]):
        code = r.get('code', '?')
        name = r.get('name', '?')
        extra = r.get('info', '')
        price = r.get('price', '')
        chg = r.get('change_pct', '')
        if price and chg:
            arrow = '🔴' if float(chg) < 0 else '🟢'
            print(f'  {i+1:2d}. {code:8s} {name:10s} ¥{float(price):>8.2f} {arrow} {float(chg):+5.1f}%')
        else:
            print(f'  {i+1:2d}. {code:8s} {name:10s} {extra[:40]}')

    print(f'\n  ⚠️  数据来源：同花顺i问财 | 仅供参考')


if __name__ == '__main__':
    import pandas as pd  # needed for fallback

    if len(sys.argv) < 2:
        print('Usage:')
        print('  python stock_screener.py "ROE>15%;PE<20"')
        print('  python stock_screener.py --template value')
        print('  python stock_screener.py --templates  (list all)')
        sys.exit(0)

    arg = sys.argv[1]

    if arg == '--templates':
        print('\nAvailable templates:')
        for name, t in TEMPLATES.items():
            print(f'  {name:12s} — {t["desc"]}')
        sys.exit(0)

    if arg == '--template' and len(sys.argv) > 2:
        tmpl = TEMPLATES.get(sys.argv[2])
        if not tmpl:
            print(f'Unknown template: {sys.argv[2]}')
            sys.exit(1)
        query = tmpl['query']
        print(f'\n  Template: {sys.argv[2]} — {tmpl["desc"]}')
    else:
        query = arg

    # Try iwencai first, then AKShare fallback
    results = search_iwencai(query)
    if not results:
        print('  (iwencai API unavailable, trying AKShare fallback...)')
        results = search_via_akshare(query)

    print_screen_results(results, query)
