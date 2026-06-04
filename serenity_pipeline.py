#!/usr/bin/env python3
"""
Serenity Pipeline v3 — 产业链瓶颈 → 候选标的 → Mistery 分析 一站式

用法:
    python serenity_pipeline.py "光模块"                      # 查看瓶颈对应标的
    python serenity_pipeline.py "光模块" --deep                # 含Mistery量化分析
    python serenity_pipeline.py --list-concepts "芯片"          # 搜索概念板块
    python serenity_pipeline.py --status                       # 查看缓存状态

数据源优先级:
    Level 0: 本地缓存 (.serenity_cache/concept_stocks_cache.json) — 最可靠
    Level 1: 同花顺 THS 概念名录 — 375 个概念
    Level 2: A股全库股票名 (5524只) 关键词匹配
"""
import sys, json, os
from datetime import datetime

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.serenity_cache')
THS_CONCEPTS_CACHE = os.path.join(CACHE_DIR, 'ths_concepts.json')
STOCKS_CACHE = os.path.join(CACHE_DIR, 'all_stocks.json')
CONCEPT_STOCKS = os.path.join(CACHE_DIR, 'concept_stocks_cache.json')

# ── 加载缓存 ──

def load_concepts() -> dict:
    """加载同花顺概念名录"""
    if os.path.exists(THS_CONCEPTS_CACHE):
        with open(THS_CONCEPTS_CACHE, 'r', encoding='utf-8') as f:
            return json.load(f)
    # 实时加载
    import akshare as ak
    df = ak.stock_board_concept_name_ths()
    boards = {str(r['code']): str(r['name']) for _, r in df.iterrows()}
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(THS_CONCEPTS_CACHE, 'w', encoding='utf-8') as f:
        json.dump(boards, f, ensure_ascii=False)
    return boards

def load_stocks() -> dict:
    """加载A股全库"""
    if os.path.exists(STOCKS_CACHE):
        with open(STOCKS_CACHE, 'r', encoding='utf-8') as f:
            return json.load(f)
    import akshare as ak
    df = ak.stock_info_a_code_name()
    stocks = {str(r['code']).zfill(6): str(r['name']) for _, r in df.iterrows()}
    with open(STOCKS_CACHE, 'w', encoding='utf-8') as f:
        json.dump(stocks, f, ensure_ascii=False)
    return stocks

def load_cache() -> dict:
    """加载本地概念→成分股缓存"""
    if os.path.exists(CONCEPT_STOCKS):
        with open(CONCEPT_STOCKS, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {'data': {}}

# ── 搜索 ──

def search_by_alias(data: dict, keyword: str) -> list:
    """在缓存的 alias 链中查找"""
    keyword = keyword.strip()
    entry = data.get(keyword)
    if entry is None:
        # 模糊匹配
        for k, v in data.items():
            if keyword in k or k in keyword:
                entry = v
                break
    if entry is None:
        return []
    
    # Follow alias chain
    seen = set()
    while entry and '_alias' in entry:
        alias = entry['_alias']
        if alias in seen:
            break
        seen.add(alias)
        entry = data.get(alias)
    
    if entry and 'stocks' in entry:
        return entry['stocks']
    return []

def search_ths(keyword: str) -> list[dict]:
    """在THS概念名录中搜索"""
    boards = load_concepts()
    return [{'code': c, 'name': n} for c, n in boards.items() if keyword in n]

def search_stock_names(keyword: str) -> list[dict]:
    """在股票名中搜索"""
    stocks = load_stocks()
    return [{'code': c, 'name': n} for c, n in stocks.items() if keyword in n]

# ── Mistery 集成 ──

def run_mistery_on_stock(code: str, name: str) -> dict:
    """对单只股票运行 Mistery 量化分析。"""
    try:
        from mistery_quantifier import MisteryQuantifier
        import akshare as ak
        # 取60日线数据
        df = ak.stock_zh_a_hist(symbol=code, period='daily', 
                                start_date='20260101', end_date='20260604',
                                adjust='qfq')
        if df is not None and len(df) > 20:
            mq = MisteryQuantifier()
            result = mq.analyze(df['收盘'].values)
            return {'code': code, 'name': name, 'mistery': result}
    except Exception as e:
        pass
    return {'code': code, 'name': name, 'mistery': None}

# ── 主管道 ──

def pipeline(bottleneck: str, deep: bool = False):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    
    print(f"\n{'='*60}")
    print(f"  Serenity Pipeline v3  —  产业链瓶颈 → A 股标的")
    print(f"  {bottleneck}  |  {ts}")
    print(f"{'='*60}")
    
    all_stocks = set()
    
    # ─── Level 0: 本地缓存 ───
    print(f"\n📦 Level 0: 本地缓存检索")
    cache = load_cache()
    data = cache.get('data', {})
    cached_stocks = search_by_alias(data, bottleneck)
    if cached_stocks:
        print(f"  ✅ 命中缓存: {len(cached_stocks)} 只标的")
        for s in cached_stocks:
            all_stocks.add((s['code'], s['name']))
            print(f"     {s['code']}  {s['name']}")
    else:
        print(f"  ⚠️  缓存未命中")
    
    # ─── Level 1: THS概念名录 ───
    print(f"\n📦 Level 1: 同花顺概念名录")
    boards = search_ths(bottleneck)
    if boards:
        print(f"  ✅ 找到 {len(boards)} 个相关概念板块:")
        for b in boards:
            print(f"     {b['code']:>6s}  {b['name']}")
            print(f"     └ 查看: 同花顺搜索「{b['name']}」")
    else:
        print(f"  ⚠️  无匹配（共 {len(load_concepts())} 个概念板块）")
        # 建议相近概念
        if len(bottleneck) >= 2:
            suggestions = search_ths(bottleneck[:2])
            if suggestions:
                print(f"     相近概念: {', '.join([b['name'] for b in suggestions[:5]])}")
    
    # ─── Level 2: 股票名匹配 ───
    print(f"\n📦 Level 2: A 股全库股票名检索")
    stocks = search_stock_names(bottleneck)
    if stocks:
        print(f"  ✅ 找到 {len(stocks)} 只名称含「{bottleneck}」的股票")
        for s in stocks[:10]:
            all_stocks.add((s['code'], s['name']))
            print(f"     {s['code']}  {s['name']}")
        if len(stocks) > 10:
            print(f"     ... 共 {len(stocks)} 只")
    else:
        print(f"  ⚠️  无匹配")
    
    # ─── 汇总 ───
    sorted_stocks = sorted(all_stocks, key=lambda x: x[0])
    
    print(f"\n{'='*60}")
    print(f"  📊 候选标的汇总")
    print(f"{'='*60}")
    print(f"  瓶颈: {bottleneck}")
    print(f"  候选: {len(sorted_stocks)} 只")
    
    if sorted_stocks:
        print(f"\n  {'代码':>6s}  {'名称':10s}")
        print(f"  {'-'*6}  {'-'*10}")
        for code, name in sorted_stocks:
            print(f"  {code:>6s}  {name:10s}")
        
        print(f"\n  🎯 后续操作:")
        print(f"  ────────────────────────────────────────────")
        for code, name in sorted_stocks[:5]:
            print(f"  基本面: python quant_factors/fundamental_engine.py {code}")
        for code, name in sorted_stocks[:5]:
            print(f"  共识:   python quant_factors/run_consensus.py {code} --no-open")
        print(f"  板块走势: python quant_factors/sector_heat.py {bottleneck}")
    
    # ─── Deep: Mistery 量化分析 ───
    if deep and sorted_stocks:
        print(f"\n{'='*60}")
        print(f"  🔍 Deep Mode: Mistery 量化分析")
        print(f"{'='*60}")
        
        from mistery_quantifier import MisteryQuantifier
        mq = MisteryQuantifier()
        
        for code, name in sorted_stocks[:5]:
            try:
                import akshare as ak
                df = ak.stock_zh_a_hist(symbol=code, period='daily',
                                        start_date='20251101', end_date='20260604',
                                        adjust='qfq')
                if df is not None and len(df) > 20:
                    result = mq.analyze(df['收盘'].values)
                    r = result
                    print(f"\n  {code} {name}:")
                    print(f"    信号: {r['signal']} (得分: {r['score']})")
                    print(f"    均线: {r['ma_status']['alignment']}  "
                          f"MA5上:{r['ma_status']['above_ma5']}  "
                          f"MA20上:{r['ma_status']['above_ma20']}")
                    print(f"    Mimiwftt规则: "
                          f"可买:{r['ma_status']['rules']['can_buy']}  "
                          f"可持:{r['ma_status']['rules']['can_hold']}  "
                          f"破5:{r['ma_status']['rules']['reduce_half']}  "
                          f"破10:{r['ma_status']['rules']['sell_all']}  "
                          f"60下:{r['ma_status']['rules']['dont_touch']}")
                else:
                    print(f"\n  {code} {name}: 数据不足")
            except Exception as e:
                print(f"\n  {code} {name}: 分析失败 ({str(e)[:40]})")
    
    print()

def list_concepts(keyword: str = ''):
    boards = load_concepts()
    print(f"\n{'='*60}")
    print(f"  同花顺概念板块搜索: 「{keyword or '全部'}」 (共 {len(boards)} 个)")
    print(f"{'='*60}\n")
    if keyword:
        matches = [(c, n) for c, n in boards.items() if keyword in n]
        for code, name in sorted(matches, key=lambda x: x[1]):
            print(f"    {code:>6s}  {name}")
    else:
        for code, name in sorted(boards.items(), key=lambda x: x[1]):
            print(f"    {code:>6s}  {name}")

def show_status():
    files = [
        ('THS 概念名录', THS_CONCEPTS_CACHE),
        ('A股全库', STOCKS_CACHE),
        ('概念→成分股映射', CONCEPT_STOCKS),
    ]
    print(f"\n{'='*60}")
    print(f"  📦 缓存状态")
    print(f"{'='*60}\n")
    for label, path in files:
        if os.path.exists(path):
            size = os.path.getsize(path)
            mtime = datetime.fromtimestamp(os.path.getmtime(path)).strftime('%m-%d %H:%M')
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                items = len(data)
            elif isinstance(data, list):
                items = len(data)
            else:
                items = '?'
            print(f"  ✅ {label:20s}  {size//1024:>4d}KB  {items:>5}条  {mtime}")
        else:
            print(f"  ❌ {label:20s}  (未生成)")
    print()

if __name__ == '__main__':
    if '-h' in sys.argv or '--help' in sys.argv:
        print(__doc__); sys.exit(0)
    if '--list-concepts' in sys.argv:
        idx = sys.argv.index('--list-concepts')
        kw = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else ''
        list_concepts(kw); sys.exit(0)
    if '--status' in sys.argv:
        show_status(); sys.exit(0)
    if '--list-all' in sys.argv:
        list_concepts(); sys.exit(0)
    
    b = sys.argv[1] if len(sys.argv) > 1 else None
    if not b:
        print("用法: python serenity_pipeline.py <瓶颈> [--deep] [--status] [--list-concepts 词]")
        sys.exit(1)
    
    deep = '--deep' in sys.argv
    pipeline(b, deep)
