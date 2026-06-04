#!/usr/bin/env python3
"""
OmniScope — 一键全链路分析 v5

用法:
    python omniscope.py "光模块"       # 板块分析：两人观点
    python omniscope.py --stock "300308"  # 个股分析：含板块+两人观点
"""
import sys, os, json, subprocess
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, '.serenity_cache')
QUANT = r'os.path.join(BASE, 'quant_factors')'

def jload(path):
    try: return json.load(open(path, 'r', encoding='utf-8'))
    except: return {}

def resolve(data, key, depth=0):
    if depth > 5: return []
    entry = data.get(key)
    if not entry:
        for k, v in data.items():
            if key in k or k in key:
                entry = v; break
    if not entry: return []
    if '_alias' in entry:
        return resolve(data, entry['_alias'], depth + 1)
    return entry.get('stocks', [])

def serenity_says(bottleneck, stocks, ths_name):
    """Serenity 对这个板块的判断 — 动态提示，由 agent 完成分析"""
    # 列举已知标的（如果有缓存）
    picks = ''
    if stocks:
        names = [s['name'] for s in stocks[:5]]
        picks = f'\n成分股: {", ".join(names)}'
    
    return f'【待分析】运用 Serenity 方法：确认超级趋势 → 拆物理供应链 → 找第2/3层瓶颈 → 定位上市公司。{picks}'


def mistery_says_sector(board_vol_data, chg_20d=None, vol_ratio=None):
    """Mistery 对这个板块时机的判断"""
    if not board_vol_data:
        return '需要板块量价数据才能判断时机。暂无数据。'
    
    lines = []
    if chg_20d > 10:
        lines.append(f'板块近20日已涨{chg_20d:.0f}%，短期偏高。「买横买坑不买竖」——现在不是追的时候。')
        lines.append(f'建议等待缩量回调至20日均线附近出现支撑信号再考虑。当前观望。')
    elif chg_20d > 3:
        lines.append(f'板块近20日涨{chg_20d:.0f}%，温和上涨中。若缩量回踩均线可关注。')
    elif chg_20d > -3:
        lines.append(f'板块近20日横盘（{chg_20d:+.1f}%），方向不明。量比{vol_ratio:.1f}x。')
        lines.append(f'等待放量选择方向。横盘期间不交易。')
    elif chg_20d > -10:
        lines.append(f'板块近20日回调{chg_20d:.0f}%，关注是否止跌。缩量止跌=买点。')
    else:
        lines.append(f'板块近20日大跌{chg_20d:.0f}%。不接飞刀，等放量止跌信号。')
    
    return '\n'.join(lines)


# ═══════════════════════════════════════════════════════════════
#  板块分析
# ═══════════════════════════════════════════════════════════════

def report_sector(bottleneck):
    cache = jload(os.path.join(CACHE, 'concept_stocks_cache.json'))
    data = cache.get('data', {})
    ths = jload(os.path.join(CACHE, 'ths_concepts.json'))
    a_stocks = jload(os.path.join(CACHE, 'all_stocks.json'))
    
    stocks = resolve(data, bottleneck)
    mapped_boards = []
    if stocks:
        for bk, bv in data.items():
            if bv and 'stocks' in bv and bv['stocks'] == stocks:
                mapped_boards.append(bk)
    
    # THS 搜索
    ths_matches = [(c, n) for c, n in ths.items() if bottleneck in n]
    search_terms = [bottleneck]
    for k, v in data.items():
        if v and '_alias' in v and v['_alias'] == bottleneck:
            search_terms.append(k)
    search_terms.extend(mapped_boards)
    ths_name = None
    for term in search_terms:
        for tc, tn in ths.items():
            if term and (term in tn or tn in term):
                ths_name = tn; break
        if ths_name: break
    
    # ── THS 量价数据 ──
    board_vol_data = {}
    chg_20d = vol_ratio = 0
    if ths_name and ths_name not in ['']:
        code = f'''import time,json,akshare as ak
time.sleep(2)
try:
 df=ak.stock_board_concept_index_ths(symbol="{ths_name}")
 if df is not None and len(df)>30:
  t=df.tail(30)
  print(json.dumps({{
   "c":[float(x) for x in t['收盘价'].values],
   "v":[float(x) for x in t['成交量'].values],
   "lc":float(t['收盘价'].iloc[-1]),"lv":float(t['成交量'].iloc[-1]),
   "va":float(t['成交量'].tail(20).mean()),"ca":float(t['收盘价'].iloc[0])
  }}))
except: pass'''
        r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=25)
        if r.stdout:
            try:
                # 找最后一行 JSON
                lines = r.stdout.strip().split('\n')
                for line in reversed(lines):
                    if line.startswith('{'):
                        d = json.loads(line)
                        board_vol_data = {
                            'close': d['c'], 'volume': d['v'],
                            'latest_close': d['lc'], 'latest_vol': d['lv'],
                            'vol_avg_20': d['va'], 'close_20d_ago': d['ca'],
                        }
                        break
            except: pass
    
    if board_vol_data:
        lc = board_vol_data['latest_close']
        lv = board_vol_data['latest_vol']
        va20 = board_vol_data['vol_avg_20']
        c20a = board_vol_data['close_20d_ago']
        chg_20d = (lc - c20a) / c20a * 100
        vol_ratio = lv / va20 if va20 > 0 else 0
    
    # ══════════ 输出 ══════════
    print(f"\n{'='*60}")
    print(f"  📊 板块分析 — {bottleneck}  |  {datetime.now().strftime('%m-%d %H:%M')}")
    print(f"{'='*60}")
    
    # Serenity 观点
    print(f"\n🧠 Serenity：「{serenity_says(bottleneck, stocks, ths_name)}」\n")
    
    # Mistery 观点
    mistery_opinion = mistery_says_sector(board_vol_data, chg_20d, vol_ratio)
    print(f"🎯 Mistery：{mistery_opinion}\n")
    
    # 补充数据
    if stocks:
        print(f"📋 成分股 ({len(stocks)}只): ", ' '.join([f"{s['code']}{s['name']}" for s in stocks[:8]]))
        if len(stocks) > 8: print(f"   ...共{len(stocks)}只")
    
    if board_vol_data:
        print(f"📈 板块量价: 近20日{chg_20d:+.1f}% | 量比{vol_ratio:.1f}x | 成交{lv/1e8:.1f}亿")
    
    # 跨概念共振
    multi_resonance = []
    for s in stocks[:15]:
        extra_boards = []
        for bk, bv in data.items():
            if bv and 'stocks' in bv and bk not in mapped_boards:
                if any(x['code'] == s['code'] for x in bv['stocks']):
                    extra_boards.append(bk)
        if extra_boards:
            multi_resonance.append(f"{s['code']}{s['name']}(+{','.join(extra_boards)})")
    if multi_resonance:
        print(f"🔗 多链共振: {' | '.join(multi_resonance[:3])}")
    
    # 操作
    if stocks:
        print(f"\n⚡ python quant_factors/fundamental_engine.py {stocks[0]['code']}")
        print(f"   python quant_factors/run_consensus.py {stocks[0]['code']} --no-open")
        print(f"   python omniscope.py --stock {stocks[0]['code']}  # 个股详情")
    print()


# ═══════════════════════════════════════════════════════════════
#  个股分析
# ═══════════════════════════════════════════════════════════════

def report_stock(code):
    stocks = jload(os.path.join(CACHE, 'all_stocks.json'))
    name = stocks.get(code, code)
    
    cache = jload(os.path.join(CACHE, 'concept_stocks_cache.json'))
    data = cache.get('data', {})
    
    # 找出所属板块
    boards = []
    for bk, bv in data.items():
        if bv and 'stocks' in bv:
            if any(s['code'] == code for s in bv['stocks']):
                boards.append(bk)
    
    print(f"\n{'='*60}")
    print(f"  📋 {code} {name}  |  {datetime.now().strftime('%m-%d %H:%M')}")
    print(f"{'='*60}")
    
    if boards:
        print(f"\n📌 所属产业链: {' / '.join(boards)}")
        
        # 对每个所属板块，输出 Serenity 和 Mistery 观点
        for b in boards[:2]:  # 最多2个板块
            # 找该板块的成分股列表
            board_stocks = resolve(data, b)
            if not board_stocks: continue
            
            # Serenity 对这板块的看法
            s_view = serenity_says(b, board_stocks, b)
            print(f"\n🧠 [板块「{b}」] Serenity：{s_view}")
            
            # 这只个股在 Serenity 框架里的定位
            # 找它在产业链中的位置（是否核心供应商、多链共振等）
            extra_boards = [bk for bk in data if bk != b and data[bk] and 'stocks' in data[bk] 
                          and any(x['code'] == code for x in data[bk]['stocks'])]
            position = f"核心供应商" if not extra_boards else f"核心供应商，同时覆盖 {', '.join(extra_boards)}"
            print(f"  📍 产业链角色: {position}")
    else:
        print(f"\n⚠️  未缓存该标的所属产业链信息")
    
    # Mistery 对这个股的看法（需要行情数据）
    print(f"\n🎯 Mistery 对这个股的观点：")
    print(f"  （需要日线行情数据判断均线位置和买卖点）")
    print(f"  条件自查:")
    print(f"  □ 20日线上方？\t（决定能不能买）")
    print(f"  □ 5日线上方？\t（决定要不要卖）")
    print(f"  □ 均线多头排列？\t（趋势健康度）")
    print(f"  □ 缩量回调？\t（买点确认）")
    print(f"  □ 锁妖塔共识方向？\t（大盘配合度）")
    
    # 锁妖塔共识
    snap = jload(r'os.path.join(BASE, 'quant_factors')')
    if snap:
        bias = snap.get('consensus', {}).get('trust_adjusted', 0)
        verdict = '看多' if bias > 0.15 else ('看空' if bias < -0.15 else '中性')
        print(f"\n  📡 锁妖塔大盘共识: {verdict} ({bias:+.2f})")
        
        # 找对这只股的 Wyckoff 信号
        for f in snap.get('firing_factors', []):
            if f.get('id','').startswith('wyckoff_'):
                direction = 'LONG' if f.get('score',0) > 0 else 'SHORT'
                print(f"  🔔 Wyckoff信号: {direction} {f['id']} (得分:{f.get('score',0):+.2f})")
                break
    
    print(f"\n⚡ 操作:")
    print(f"   python quant_factors/fundamental_engine.py {code}")
    print(f"   python quant_factors/run_consensus.py {code} --no-open")
    print(f"   python omniscope.py \"{boards[0] if boards else ''}\"  # 查看板块全景")
    print()


if __name__ == '__main__':
    if '--stock' in sys.argv:
        idx = sys.argv.index('--stock')
        code = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else ''
        if code: report_stock(code)
        sys.exit(0)
    
    q = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith('-') else ''
    if not q:
        print("OmniScope v5")
        print("  python omniscope.py \"光模块\"          # 板块分析（Serenity+Mistery观点）")
        print("  python omniscope.py --stock \"300308\"   # 个股分析（含板块+两人观点）")
        sys.exit(1)
    
    if q.isdigit() and len(q) == 6:
        report_stock(q)
    else:
        report_sector(q)
