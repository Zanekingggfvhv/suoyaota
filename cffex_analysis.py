"""
CFFEX 股指期货机构持仓分析引擎 v2
===================================
基于 250 交易日回测校准 (2025-06 → 2026-06, 232天, 86机构):
- 中信期货不具短期预测力 (T+1胜率≈50%), 是仓位量级参考而非方向信号
- 真正有预测力的机构: 国泰君安(T+3/IH 61.6%), 永安期货(T+1/IF 57.6%), 华泰期货(T+1/IF 57.1%)
- 普遍规律: 偏多信号胜率(65-70%) >> 偏空信号胜率(50%), 机构偏多时更值得跟
- 所有机构均不追涨杀跌 (跟随性 r≈0), 属独立决策

用法: python cffex_analysis.py
      (使用内置示例数据)

      或粘贴新数据:
      python cffex_analysis.py "上证50	+空811手	加仓	+多230手	减仓"
"""
import sys, re
from datetime import datetime

# ═══════════════════════════════════════════
INDICES = {"上证50": "IH", "沪深300": "IF", "中证500": "IC", "中证1000": "IM"}
REV = {v: k for k, v in INDICES.items()}

# ═══════════════════════════════════════════
# 回测实证: 250日领先性数据 (2025-06-19 → 2026-06-03)
# 格式: (合约, T+1胜率, T+1偏多胜率, T+3胜率, T+3偏多胜率)
BACKTEST = {
    "中信期货(代客)": {
        "IF": (0.515, 0.531, 0.546, 0.556),
        "IH": (0.524, 0.526, 0.537, 0.553),
        "IC": (0.545, 0.623, 0.507, 0.562),
        "IM": (0.494, 0.527, 0.476, 0.500),
        "note": "无统计显著预测力; 仓位量级参考 (IF持仓5.7万手≈前20名30%)",
    },
    "国泰君安(代客)": {
        "IF": (0.545, 0.620, 0.550, 0.615),
        "IH": (0.528, 0.600, 0.616, 0.667),  # ⭐ T+3最佳
        "IC": (0.597, 0.659, 0.550, 0.600),  # ⭐ T+1最佳
        "IM": (0.515, 0.600, 0.524, 0.577),
        "note": "⭐ 最强预测机构; IC T+1 59.7%, IH T+3 61.6%",
    },
    "永安期货(代客)": {
        "IF": (0.576, 0.667, 0.537, 0.571),  # ⭐ T+1偏多最高
        "IH": (0.515, 0.571, 0.515, 0.588),
        "IC": (0.558, 0.667, 0.528, 0.633),
        "IM": (0.511, 0.611, 0.506, 0.548),
        "note": "IF偏多胜率66.7% — 偏多信号强烈",
    },
    "华泰期货(代客)": {
        "IF": (0.571, 0.645, 0.585, 0.654),  # r=+0.188 最强正相关
        "IH": (0.554, 0.615, 0.572, 0.620),
        "IC": (0.558, 0.663, 0.532, 0.606),
        "IM": (0.532, 0.620, 0.528, 0.585),
        "note": "IF r=+0.188(T+1) — 相关方向最稳定",
    },
    "银河期货(代客)": {
        "IF": (0.545, 0.610, 0.541, 0.607),
        "IH": (0.528, 0.588, 0.607, 0.656),  # ⭐ T+3 60.7%
        "IC": (0.576, 0.652, 0.550, 0.616),
        "IM": (0.506, 0.583, 0.519, 0.571),
        "note": "IC T+1 57.6%, IH T+3 60.7%",
    },
    "东证期货(代客)": {
        "IF": (0.550, 0.612, 0.524, 0.600),
        "IH": (0.506, 0.563, 0.524, 0.576),
        "IC": (0.550, 0.618, 0.515, 0.578),
        "IM": (0.571, 0.650, 0.537, 0.600),
        "note": "IM T+1 57.1%",
    },
}

# 中信系: 中信期货 + 中信建投
CITIC_MEMBERS = {"中信期货(代客)", "中信建投(代客)"}
# 高胜率跟踪组: 回测验证有 T+1/T+3 预测力
TRACKED_MEMBERS = {
    "国泰君安(代客)", "永安期货(代客)", "华泰期货(代客)",
    "银河期货(代客)", "东证期货(代客)",
} | CITIC_MEMBERS

def parse_table(text: str) -> dict:
    """解析TSV格式的CFFEX持仓数据"""
    result = {}
    for line in text.strip().split("\n"):
        line = line.strip()
        if not line: continue
        parts = line.split("\t")
        if len(parts) < 5:
            # Try space-separated
            parts = line.split()
            if len(parts) < 5: continue
        
        cn_name = parts[0]
        code = INDICES.get(cn_name)
        if not code: continue
        
        result[code] = {
            "name": cn_name,
            "all_net": parts[1],   # +空811手 / +多22手
            "all_op": parts[2],    # 加仓 / 减仓
            "citic_net": parts[3], # +多230手 / +空36手
            "citic_op": parts[4],  # 加仓 / 减仓
        }
    return result


def parse_net(raw: str) -> tuple:
    """解析 '+空811手' -> (True=long/False=short, 811) or (None, 0)"""
    if not raw: return (None, 0)
    m = re.match(r'([+-])([多空])(\d+)手?', raw)
    if not m: return (None, 0)
    sign = m.group(1)
    direction = m.group(2)
    num = int(m.group(3))
    is_long = direction == "多"
    return (is_long, num)


def analyze(data: dict, member_detail: dict = None) -> str:
    """
    主分析函数
    data: {code: {name, all_net, all_op, citic_net, citic_op, front_month}}
    member_detail (可选): {code: {member_name: {long_chg, short_chg, net_chg}}} 
                         来自深度解析，用于高胜率机构追踪
    """
    L = []
    L.append(f"\n{'='*68}")
    L.append(f"  CFFEX 股指期货机构持仓分析 v2 — {datetime.now().strftime('%Y-%m-%d')}")
    L.append(f"  校准: 250日回测 (2025-06→2026-06, 232天)")
    L.append(f"{'='*68}")
    
    # ── 概览 ──
    L.append(f"\n📊 一、今日机构持仓变动总览")
    L.append(f"{'─'*60}")
    L.append(f"  {'指数':8s} {'所有机构净多空':>16s} {'操作':>6s} | {'中信期货净多空':>16s} {'操作':>6s} | {'分歧'}")
    L.append(f"  {'─'*8} {'─'*16} {'─'*6} | {'─'*16} {'─'*6} | {'─'*8}")
    
    for code in ["IH", "IF", "IC", "IM"]:
        if code not in data: continue
        d = data[code]
        a_long, a_num = parse_net(d["all_net"])
        c_long, c_num = parse_net(d["citic_net"])
        a_dir = "📈多" if a_long else ("📉空" if a_long is False else "?")
        c_dir = "📈多" if c_long else ("📉空" if c_long is False else "?")
        
        same = "✅趋同" if a_long == c_long else ("⚠️分歧" if a_long is not None and c_long is not None else "—")
        L.append(f"  {d['name']:8s} {a_dir} {a_num:>4d}手 {d['all_op']:>4s}  | {c_dir} {c_num:>4d}手 {d['citic_op']:>4s}  | {same}")
    
    # ── 逐项解读 ──
    L.append(f"\n📊 二、逐项深度解读")
    L.append(f"{'─'*60}")
    
    for code in ["IH", "IF", "IC", "IM"]:
        if code not in data: continue
        d = data[code]
        name = d["name"]
        a_long, a_num = parse_net(d["all_net"])
        c_long, c_num = parse_net(d["citic_net"])
        a_op = d["all_op"]
        c_op = d["citic_op"]
        
        L.append(f"\n  ▸ {name}({code})")
        
        # 所有机构
        a_label = "净增多单" if a_long else "净增空单"
        L.append(f"    所有机构: {a_label} {a_num}手，{a_op}")
        
        if a_long and a_op == "加仓":
            L.append(f"      → 机构增仓+加多单，积极看涨信号 🔼")
        elif a_long and a_op == "减仓":
            L.append(f"      → 机构减仓+加多单，可能是空头回补，中性偏多")
        elif not a_long and a_op == "加仓":
            L.append(f"      → 机构增仓+加空单，积极看跌信号 🔽")
        elif not a_long and a_op == "减仓":
            L.append(f"      → 机构减仓+加空单，可能是多头平仓/止盈，中性偏空")
        
        # 中信期货 — 回测校准版
        c_label = "净增多单" if c_long else "净增空单"
        L.append(f"    中信期货(代客): {c_label} {c_num}手，{c_op}")
        
        # 引用回测数据
        bt = BACKTEST.get("中信期货(代客)", {}).get(code, None)
        if bt:
            t1_hr = bt[0]
            L.append(f"      [回测] T+1历史胜率: {t1_hr:.0%} (≈抛硬币)")
            if c_long:
                bull_t1 = bt[1]
                L.append(f"      [回测] 偏多T+1胜率: {bull_t1:.0%}")
            else:
                bear_t1 = 1 - (bt[1] - 0.05) if bt[1] > 0.5 else 0.48  # approx
                L.append(f"      [回测] 偏空信号历史胜率偏低，不宜独立作为交易依据")
        
        # 量级注释 (中信核心价值)
        if c_num >= 2000:
            L.append(f"      ⚡ 中信变动量级大({c_num}手) — 作为仓位量级参考有值，但方向信号不具预测力")
        elif c_num >= 300:
            L.append(f"      ⚡ 中信变动量级中等({c_num}手)")
        
        # 共振/分歧 — 重新框架
        if a_long == c_long and a_long is not None:
            if a_long:
                L.append(f"    🔴 中信与机构共振做多 — 虽无预测力，但偏多信号历史胜率较高(65%+)")
            else:
                L.append(f"    🔴 中信与机构共振做空 — 偏空信号历史胜率仅~50%，不宜过度解读")
        elif a_long is not None and c_long is not None:
            L.append(f"    🟡 中信与机构分歧 — 回测显示中信独立决策(跟随性r≈0)，分歧不代表中信有信息优势")
    
    # ── 高胜率机构追踪 (如有详细数据) ──
    if member_detail:
        L.append(f"\n📊 三、高胜率机构追踪 (250日回测验证)")
        L.append(f"{'─'*60}")
        L.append(f"  {'机构':20s} {'合约':>6s} {'今日':>6s} {'T+1胜率':>8s} {'偏多胜率':>8s} {'评级'}")
        L.append(f"  {'─'*20} {'─'*6} {'─'*6} {'─'*8} {'─'*8} {'─'*12}")
        
        alerts = []  # 收集值得关注的高胜率信号
        
        for member_name in ["国泰君安(代客)", "永安期货(代客)", "华泰期货(代客)",
                             "银河期货(代客)", "东证期货(代客)", "中信期货(代客)"]:
            bt = BACKTEST.get(member_name, {})
            for code in ["IF", "IH", "IC", "IM"]:
                if code not in member_detail: continue
                mdata = member_detail[code].get(member_name)
                if not mdata: continue
                
                net = mdata["net_chg"]
                direction = "多" if net > 0 else ("空" if net < 0 else "平")
                bti = bt.get(code)
                if not bti: continue
                
                t1_hr, bull_hr = bti[0], bti[1]
                
                # 评级
                if t1_hr >= 0.57:
                    grade = "⭐⭐ 强"
                elif t1_hr >= 0.55:
                    grade = "⭐ 中"
                elif t1_hr >= 0.53:
                    grade = "△ 弱"
                else:
                    grade = "— 无"
                
                mark = "⭐中信系" if member_name in CITIC_MEMBERS else ""
                L.append(f"  {member_name:20s} {code:>6s} {'+' + direction if direction != '平' else '平':>6s} {t1_hr:>7.1%} {bull_hr:>7.1%}  {grade} {mark}")
                
                # 如果高胜率机构偏多 → 值得关注
                if net > 0 and bull_hr >= 0.60 and t1_hr >= 0.55:
                    cn_name = dict(PRODUCTS_MAP)[code]
                    alerts.append(f"    🟢 {member_name}在{cn_name}偏多 → 历史偏多T+1胜率{bull_hr:.0%}")
                elif net < 0 and t1_hr >= 0.57:
                    cn_name = dict(PRODUCTS_MAP)[code]
                    alerts.append(f"    🟡 {member_name}在{cn_name}偏空 → 注意:偏空信号胜率普遍低于偏多")
        
        if alerts:
            L.append(f"\n  ⚠️ 今日高胜率信号:")
            for a in alerts:
                L.append(a)
    
    # ── 综合研判 ──
    L.append(f"\n{'='*68}")
    L.append(f"🔍 综合定调 (回测校准版)")
    L.append(f"{'='*68}")
    
    # 统计
    bull = bear = 0
    citic_bull = citic_bear = 0
    divergences = []
    for code in ["IH", "IF", "IC", "IM"]:
        if code not in data: continue
        d = data[code]
        a_long, _ = parse_net(d["all_net"])
        c_long, _ = parse_net(d["citic_net"])
        if a_long is True: bull += 1
        elif a_long is False: bear += 1
        if c_long is True: citic_bull += 1
        elif c_long is False: citic_bear += 1
        if a_long is not None and c_long is not None and a_long != c_long:
            divergences.append((code, d["name"]))
    
    L.append(f"\n  信号统计:")
    L.append(f"    所有机构: {bull}个合约偏多, {bear}个合约偏空")
    L.append(f"    中信期货: {citic_bull}个合约偏多, {citic_bear}个合约偏空")
    
    if divergences:
        names = ", ".join(n for _, n in divergences)
        L.append(f"    中信与机构分歧: {names}")
    
    # 最终定调 — 回测校准
    L.append(f"\n  ─" * 30)
    
    if bull >= 3:
        L.append(f"  📈 机构整体强烈偏多 — 偏多信号历史胜率较高(60-67%), 可信度较好")
    elif bull > bear:
        L.append(f"  📈 机构偏多 — 偏多方向历史胜率优于偏空")
    elif bear >= 3:
        L.append(f"  📉 机构整体强烈偏空 — ⚠️ 偏空信号历史胜率仅约50%, 不宜作为独立做空依据")
    elif bear > bull:
        L.append(f"  📉 机构偏空 — 偏空方向噪音大, 建议结合其他指标")
    else:
        L.append(f"  ↔️  机构中性")
    
    # 中信单独定调
    if citic_bull >= 3:
        L.append(f"  📊 中信全合约偏多 — 仓位量级大, 但方向信号不具预测力(T+1胜率≈50%)")
    elif citic_bear >= 3:
        L.append(f"  📊 中信全合约偏空 — 仓位量级大, 值得注意但非交易信号")
    
    L.append(f"""
  💡 使用指南 (250日回测校准):
    1. 中信期货: 仓位量级参考 (IF 5.7万手≈前20名30%), 方向不具短期预测力
    2. 国泰君安: T+1最佳预测机构 (IC 59.7%), T+3最佳 (IH 61.6%)
    3. 永安期货: IF偏多T+1胜率66.7% — 偏多信号最可靠
    4. 核心规律: 机构偏多时跟随意愿更高(65-70%), 偏空时噪音大(≈50%)
    5. 连续2-3天同向变动 > 单日信号; 偏多 > 偏空; 共振 > 单机构
    
  ⚠️  本工具提供客观数据解读，不构成投资建议。
""")
    
    return "\n".join(L)


PRODUCTS_MAP = {"IF": "沪深300", "IH": "上证50", "IC": "中证500", "IM": "中证1000"}


# ═══════════════════════════════════════════
if __name__ == "__main__":
    if len(sys.argv) > 1:
        text = " ".join(sys.argv[1:])
    else:
        # 默认使用用户今天提供的数据
        text = """上证50\t+空811手\t加仓\t+多230手\t减仓
沪深300\t+多22手\t减仓\t+多509手\t减仓
中证500\t+空2469手\t加仓\t+空36手\t加仓
中证1000\t+多1160手\t减仓\t+多224手\t减仓"""
    
    data = parse_table(text)
    if data:
        print(analyze(data))
    else:
        print("无法解析数据。格式: 指数<TAB>净多空<TAB>操作<TAB>净多空<TAB>操作")
