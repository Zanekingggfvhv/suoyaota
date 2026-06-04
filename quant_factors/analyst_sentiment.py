#!/usr/bin/env python3
"""Analyst Sentiment Module — 研报情绪 + 分析师评级追踪.

Usage:
    python analyst_sentiment.py 600519    # Analyst consensus for a stock
    python analyst_sentiment.py --hot     # Most-upgraded stocks recently
"""
import sys, json
from datetime import datetime, timedelta


def fetch_analyst_ratings(code: str) -> dict:
    """Fetch analyst rating summary for an A-share stock.

    Returns: {consensus, buy_count, hold_count, sell_count, target_price, latest_reports}
    """
    try:
        import akshare as ak
        # Get research reports for this stock
        df = ak.stock_research_report_em(symbol=code)
        if df is None or len(df) == 0:
            return {}

        latest = df.head(20)  # recent 20 reports

        # Column name changed: '评级' → '东财评级' (akshare v2.x)
        rating_col = '东财评级' if '东财评级' in latest.columns else '评级'
        ratings = latest[rating_col].value_counts().to_dict() if rating_col in latest.columns else {}

        buy = ratings.get('买入', 0) + ratings.get('增持', 0) + ratings.get('强烈推荐', 0) + ratings.get('推荐', 0)
        hold = ratings.get('中性', 0) + ratings.get('持有', 0) + ratings.get('谨慎推荐', 0)
        sell = ratings.get('减持', 0) + ratings.get('卖出', 0) + ratings.get('回避', 0)

        # No target price / latest price in current API — skip upside
        avg_target = None
        latest_price = None
        upside = None

        return {
            'code': code,
            'total_reports': len(latest),
            'buy': buy,
            'hold': hold,
            'sell': sell,
            'consensus': 'BUY' if buy > hold + sell else 'HOLD' if hold > buy else 'MIXED',
            'avg_target': avg_target,
            'latest_price': latest_price,
            'upside_pct': upside,
        }
    except Exception as e:
        print(f'  [warn] analyst ratings ({code}): {e}')
        return {}


def print_sentiment_report(result: dict):
    """Print formatted analyst sentiment report."""
    if not result:
        print('  No analyst data available.')
        return

    print(f'\n{"="*60}')
    print(f'  📋 分析师研报情绪 — {result.get("code", "?")}')
    print(f'{"="*60}')

    buy = result.get('buy', 0)
    hold = result.get('hold', 0)
    sell = result.get('sell', 0)
    total = result.get('total_reports', 0)
    consensus = result.get('consensus', 'N/A')

    emoji = '🟢' if consensus == 'BUY' else '🟡' if consensus == 'HOLD' else '🔴'

    print(f'\n  共识评级: {emoji} {consensus}')
    print(f'  近20份研报: 买入/增持 {buy} | 中性 {hold} | 减持/卖出 {sell}')
    print(f'  买入比例: {buy/total*100:.0f}%' if total > 0 else '')

    target = result.get('avg_target')
    price = result.get('latest_price')
    upside = result.get('upside_pct')
    if target and price:
        print(f'  平均目标价: ¥{target:.2f}  (当前 ¥{price:.2f}, 上涨空间 {upside:+.1f}%)')
    elif target:
        print(f'  平均目标价: ¥{target:.2f}')

    # Score: buy ratio * 100, adjusted by upside
    buy_ratio = buy / total if total > 0 else 0.5
    sentiment_score = round(buy_ratio * 70 + min((upside or 0) / 2, 30), 1)
    sentiment_score = max(10, min(95, sentiment_score))

    print(f'\n  情绪评分: {sentiment_score:.0f}/100')
    print(f'  ⚠️  分析师情绪≠未来走势，仅供参考')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('Usage: python analyst_sentiment.py <CODE>')
        print('  python analyst_sentiment.py 600519')
        sys.exit(0)

    code = sys.argv[1]
    result = fetch_analyst_ratings(code)
    print_sentiment_report(result)

    # Save cache for sandbox
    import os as _os
    cache_dir = _os.path.join(_os.path.dirname(_os.path.dirname(__file__)), 'analyst_cache')
    _os.makedirs(cache_dir, exist_ok=True)
    cache_file = _os.path.join(cache_dir, f'{code}.json')
    with open(cache_file, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f'  💾 缓存已写入 {cache_file}')
