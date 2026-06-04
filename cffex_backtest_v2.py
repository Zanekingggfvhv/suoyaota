"""
CFFEX 机构持仓 领先性/同步性 回测引擎
======================================
从 CFFEX 官网拉历史持仓，测试机构信号对后市的预测能力
- 同步: T日信号 × T日涨跌 (已做的)
- 领先: T日信号 × T+N日涨跌 (N=1,2,3,5,10)
- 跟随: T日信号 × T-1日涨跌 (机构追涨杀跌?)
- 中信专项 + 全机构排名

用法: python cffex_backtest_v2.py [回看天数] [--top N]
"""
import sys, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from collections import defaultdict
import json, io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
CFFEX_URL = "http://www.cffex.com.cn/sj/ccpm"
PRODUCTS = [("IF", "沪深300"), ("IH", "上证50"), ("IC", "中证500"), ("IM", "中证1000")]
INDEX_CODES = {"IF": "1.000300", "IH": "1.000016", "IC": "1.000905", "IM": "1.000852"}
LEAD_OFFSETS = [0, 1, 2, 3, 5, 10]  # 0=同步, 1=领先1天, ...
MIN_SAMPLES = 20

# ═══════════════════════ 工具函数 ═══════════════════════

def get_trading_days(end_date, count):
    dt = datetime.strptime(end_date, "%Y-%m-%d") if isinstance(end_date, str) else end_date
    days = []
    while len(days) < count:
        if dt.weekday() < 5:
            days.append(dt.strftime("%Y-%m-%d"))
        dt -= timedelta(days=1)
    return sorted(days)

# Sina 代码映射
SINA_CODES = {"IF": "sh000300", "IH": "sh000016", "IC": "sh000905", "IM": "sh000852"}

def fetch_index_returns(days):
    """
    获取指数日收益。优先 Sina API，备选 EastMoney。
    返回 {date: {IF: return_pct, ...}}
    """
    returns = defaultdict(dict)
    day_set = set(days)
    
    # ── 方案A: Sina 日K线 (稳定性最好) ──
    success = 0
    for code, sina_code in SINA_CODES.items():
        try:
            url = f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={sina_code}&scale=240&ma=no&datalen={len(days)+30}"
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Referer": "https://finance.sina.com.cn/",
            })
            raw = urllib.request.urlopen(req, timeout=20).read().decode("gbk", errors="replace")
            data = json.loads(raw)
            # Sina 日K线只有 OHLCV, 自己用 close 算涨跌幅
            prev_close = None
            for item in data:
                d = item.get("day", "")
                close = float(item.get("close", 0) or 0)
                if prev_close and prev_close != 0 and d in day_set:
                    pct = (close - prev_close) / prev_close * 100
                    returns[d][code] = pct
                prev_close = close
            if any(d in returns for d in day_set):
                success += 1
        except Exception as e:
            pass
    
    if success >= 3:
        print(f"      [Sina] 获取到 {len(returns)} 天 × {success} 指数")
        return dict(returns)
    
    # ── 方案B: EastMoney (备用) ──
    print(f"      Sina 部分失败({success}/4), 尝试 EastMoney...")
    returns = defaultdict(dict)
    for code, full_code in INDEX_CODES.items():
        for attempt in range(3):
            try:
                url = (
                    f"https://push2his.eastmoney.com/api/qt/stock/kline/get?"
                    f"secid={full_code}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
                    f"&klt=101&fqt=1&end=20500101&lmt={len(days)+30}"
                )
                req = urllib.request.Request(url, headers={
                    "User-Agent": UA,
                    "Referer": "https://quote.eastmoney.com/",
                    "Accept": "*/*",
                })
                resp = urllib.request.urlopen(req, timeout=20)
                data = json.loads(resp.read().decode("utf-8"))
                for kline in data.get("data", {}).get("klines", []):
                    parts = kline.split(",")
                    if parts[0] in day_set:
                        returns[parts[0]][code] = float(parts[8]) if len(parts) > 8 else 0
                break
            except Exception as e:
                if attempt == 2:
                    print(f"      [warn] {code} 获取失败(已重试3次): {e}")
    
    return dict(returns)

def parse_cffex_members(xml_text):
    root = ET.fromstring(xml_text)
    instruments = sorted({d.findtext("instrumentid","") for d in root.findall("data")})
    if not instruments: return {}
    front = instruments[0]
    members = {}
    for data in root.findall("data"):
        if data.findtext("instrumentid") != front: continue
        if int(data.findtext("rank", "999")) > 20: continue
        dtype = data.findtext("datatypeid", "")
        name = data.findtext("shortname", "")
        var = int(float(data.findtext("varvolume", "0") or 0))
        if name not in members:
            members[name] = {"long_chg": 0, "short_chg": 0}
        if dtype == "2": members[name]["long_chg"] = var
        elif dtype == "0": members[name]["short_chg"] = var
    for m in members.values():
        m["net_chg"] = m["long_chg"] - m["short_chg"]
    return members

def pearson_r(xs, ys):
    n = len(xs)
    if n < 5: return 0
    sx = sum(xs); sy = sum(ys)
    sxy = sum(x*y for x,y in zip(xs,ys))
    sx2 = sum(x*x for x in xs); sy2 = sum(y*y for y in ys)
    denom = ((n*sx2 - sx*sx) * (n*sy2 - sy*sy)) ** 0.5
    return (n*sxy - sx*sy) / denom if denom else 0

def hit_rate(signals, returns):
    """方向一致率"""
    n = len(signals)
    if n == 0: return 0
    correct = sum(1 for s, r in zip(signals, returns)
                  if (s > 0 and r > 0) or (s < 0 and r < 0))
    return correct / n

def directional_hit_rate(signals, returns, direction):
    """指定方向的胜率: direction='bull' 只看信号>0, 'bear' 只看信号<0"""
    pairs = [(s, r) for s, r in zip(signals, returns) if 
             (direction == 'bull' and s > 0) or (direction == 'bear' and s < 0)]
    if not pairs: return 0
    correct = sum(1 for s, r in pairs if (s > 0 and r > 0) or (s < 0 and r < 0))
    return correct / len(pairs)

# ═══════════════════════ 核心: 领先性分析 ═══════════════════════

def analyze_member_leads(member_name, code, cn_name,
                         date_seq, cffex_data, index_returns,
                         offsets):
    """
    对一个 (机构, 合约) 组合, 测试所有领先/滞后偏移
    offsets: [0, 1, 2, 3, 5, 10] 其中0=同步
    返回 {offset: {r, hit_rate, bull_rate, bear_rate, n, signals, returns}}
    """
    # 先构建原始序列: date -> (member_signal, index_return)
    raw = {}  # date_str -> (signal, ret)
    for d in date_seq:
        ret = index_returns.get(d, {}).get(code)
        member = cffex_data.get(d, {}).get(code, {}).get(member_name)
        if ret is not None and member is not None:
            raw[d] = (1 if member["net_chg"] > 0 else (-1 if member["net_chg"] < 0 else 0), ret)
    
    sorted_dates = sorted(raw.keys())
    results = {}
    
    for offset in offsets:
        signals, returns_list = [], []
        for i, d in enumerate(sorted_dates):
            target_idx = i + offset
            if target_idx >= len(sorted_dates):
                continue
            target_date = sorted_dates[target_idx]
            signal = raw[d][0]  # T日信号
            ret = raw[target_date][1] if offset >= 0 else raw[d][1]  # 对offset<0另有处理
            signals.append(signal)
            returns_list.append(ret)
        
        if len(signals) < MIN_SAMPLES:
            continue
        
        r = pearson_r(signals, returns_list)
        hr = hit_rate(signals, returns_list)
        bull_hr = directional_hit_rate(signals, returns_list, 'bull')
        bear_hr = directional_hit_rate(signals, returns_list, 'bear')
        
        results[offset] = {
            "r": r, "hit_rate": hr, "bull_rate": bull_hr, "bear_rate": bear_hr,
            "n": len(signals),
        }
    
    # 额外: 跟随性 (T-1 收益 → T日信号)
    # 即: 是否机构在追涨杀跌?
    signals_follow, returns_follow = [], []
    for i, d in enumerate(sorted_dates):
        if i == 0: continue
        prev_date = sorted_dates[i-1]
        prev_ret = raw[prev_date][1]  # T-1 收益
        signal = raw[d][0]  # T日信号
        signals_follow.append(prev_ret)  # 用收益当"信号"
        returns_follow.append(signal)  # 用信号当"响应"
    
    if len(signals_follow) >= MIN_SAMPLES:
        r = pearson_r(signals_follow, returns_follow)
        hr = hit_rate(signals_follow, returns_follow)
        # 注意: 这里 sign=prev_ret>0 意思"昨天涨了", return=signal>0 意思"今天偏多"
        results[-1] = {"r": r, "hit_rate": hr, "bull_rate": 0, "bear_rate": 0, "n": len(signals_follow)}
    
    return results


def backtest(lookback=250):
    end_date = datetime.now().strftime("%Y-%m-%d")
    trading_days = get_trading_days(end_date, lookback)
    
    print(f"\n{'='*90}")
    print(f"  CFFEX 机构持仓 领先性/同步性 回测")
    print(f"  窗口: {trading_days[0]} → {trading_days[-1]} ({len(trading_days)} 个交易日)")
    print(f"{'='*90}")
    
    # ── 获取指数收益 ──
    print(f"\n[1/3] 获取指数日收益...")
    index_returns = fetch_index_returns(trading_days)
    print(f"      获取到 {len(index_returns)} 天指数数据")
    
    # ── 获取 CFFEX 持仓 ──
    print(f"\n[2/3] 获取 CFFEX 历史持仓...")
    cffex_data = defaultdict(lambda: defaultdict(dict))
    fetched = 0
    
    for date_str in trading_days:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        for code, cn_name in PRODUCTS:
            url = f"{CFFEX_URL}/{dt.year}{dt.month:02d}/{dt.day:02d}/{code}.xml"
            try:
                req = urllib.request.Request(url, headers={
                    "User-Agent": UA,
                    "Referer": "http://www.cffex.com.cn/cn/ccpm.html",
                })
                xml_text = urllib.request.urlopen(req, timeout=10).read().decode("utf-8")
                members = parse_cffex_members(xml_text)
                if members:
                    cffex_data[date_str][code] = members
                    fetched += 1
            except:
                pass
        if fetched % 50 == 0 and fetched > 0:
            print(f"      已获取 {fetched} 条...", end="\r")
    print(f"\n      共获取 {fetched} 条有效持仓记录")
    
    # ── 收集机构 ──
    all_members = set()
    for date_data in cffex_data.values():
        for code_data in date_data.values():
            all_members.update(code_data.keys())
    print(f"      共出现 {len(all_members)} 个机构会员")
    
    # ── 对齐日期 ──
    date_seq = sorted(set(cffex_data.keys()) & set(index_returns.keys()))
    print(f"      对齐后 {len(date_seq)} 个共同交易日")
    
    # ── 逐机构分析 ──
    print(f"\n[3/3] 运行领先性分析...")
    
    # 结果结构: results[member_name][code] = {offset: stats}
    all_results = {}
    
    count = 0
    total = len(all_members) * len(PRODUCTS)
    for member_name in sorted(all_members):
        all_results[member_name] = {}
        for code, cn_name in PRODUCTS:
            count += 1
            leads = analyze_member_leads(
                member_name, code, cn_name,
                date_seq, cffex_data, index_returns,
                [0, 1, 2, 3, 5, 10]
            )
            if leads:
                all_results[member_name][code] = leads
            if count % 50 == 0:
                print(f"      进度 {count}/{total}...", end="\r")
    print(f"\n      完成 {count} 个组合分析")
    
    # ═══════════════════════ 输出 ═══════════════════════
    
    # ── 中信专项: 领先性热力图 ──
    print(f"\n{'='*90}")
    print(f"  ⭐ 中信系 — 领先性矩阵 (r值 / 胜率)")
    print(f"{'='*90}")
    
    for member_name in ["中信期货(代客)", "中信建投(代客)"]:
        if member_name not in all_results:
            continue
        print(f"\n  ┌─ {member_name}")
        header = f"  │ {'合约':10s}"
        for off in [0, 1, 2, 3, 5, 10]:
            label = f"T+{off}" if off > 0 else "同步"
            header += f" {'':>4s}{label:>10s}"
        print(header)
        print(f"  │{'─'*10}{'─'*90}")
        
        for code, cn_name in PRODUCTS:
            if code not in all_results[member_name]:
                continue
            leads = all_results[member_name][code]
            row = f"  │ {cn_name:8s} "
            for off in [0, 1, 2, 3, 5, 10]:
                if off in leads:
                    ld = leads[off]
                    sig = "✓" if ld["hit_rate"] > 0.55 else ("✗" if ld["hit_rate"] < 0.45 else "~")
                    row += f" r={ld['r']:+6.3f} {ld['hit_rate']:.0%}{sig}"
                else:
                    row += f" {'─':>17s}"
            print(row)
        
        # 跟随性
        print(f"  │")
        row2 = f"  │ {'跟随(追涨杀跌)':10s} "
        for code, cn_name in PRODUCTS:
            if code in all_results[member_name] and -1 in all_results[member_name][code]:
                ld = all_results[member_name][code][-1]
                sig = "追涨杀跌!" if ld["r"] > 0.15 else ("反向交易" if ld["r"] < -0.15 else "独立")
                row2 += f" {code}: r={ld['r']:+6.3f} {sig}"
        print(row2)
    
    # ── 全机构领先性排名: 按 T+1 胜率 ──
    print(f"\n{'='*90}")
    print(f"  全机构 T+1 领先性排名 (T日信号 → T+1日涨跌, N≥{MIN_SAMPLES})")
    print(f"{'='*90}")
    print(f"  {'机构':20s} {'合约':>6s} {'N':>5s} {'r(T+1)':>8s} {'胜率':>7s} {'偏多':>7s} {'偏空':>7s} {'r(同步)':>8s}")
    print(f"  {'─'*20} {'─'*6} {'─'*5} {'─'*8} {'─'*7} {'─'*7} {'─'*7} {'─'*8}")
    
    ranking = []
    for member_name, codes in all_results.items():
        for code, leads in codes.items():
            if 1 not in leads:  # 需要T+1数据
                continue
            ld1 = leads[1]
            ld0 = leads.get(0, {})
            cn_name = dict(PRODUCTS)[code]
            ranking.append({
                "member": member_name,
                "code": code,
                "cn_name": cn_name,
                "n": ld1["n"],
                "r_t1": ld1["r"],
                "hit_t1": ld1["hit_rate"],
                "bull_t1": ld1["bull_rate"],
                "bear_t1": ld1["bear_rate"],
                "r_t0": ld0.get("r", 0),
                "is_citic": "中信" in member_name,
            })
    
    ranking.sort(key=lambda x: -x["hit_t1"])
    
    for r in ranking[:30]:
        mark = " ⭐" if r["is_citic"] else ""
        bar = "█" * max(1, int((r["hit_t1"] - 0.4) * 30))
        print(f"  {r['member']:20s} {r['code']:>6s} {r['n']:>5d} {r['r_t1']:>+8.3f} {r['hit_t1']:>6.1%} {r['bull_t1']:>6.1%} {r['bear_t1']:>6.1%} {r['r_t0']:>+8.3f}  {bar}{mark}")
    
    # ── 最佳领先指标 ──
    print(f"\n{'='*90}")
    print(f"  📊 各领先偏移的最佳机构 (按胜率)")
    print(f"{'='*90}")
    
    for off in [1, 2, 3, 5, 10]:
        best = []
        for member_name, codes in all_results.items():
            for code, leads in codes.items():
                if off not in leads: continue
                ld = leads[off]
                cn_name = dict(PRODUCTS)[code]
                best.append({
                    "member": member_name, "code": code, "cn_name": cn_name,
                    "r": ld["r"], "hit": ld["hit_rate"], "n": ld["n"],
                    "is_citic": "中信" in member_name,
                })
        best.sort(key=lambda x: -x["hit"])
        
        print(f"\n  ── T+{off} 领先性 TOP 10 ──")
        print(f"  {'机构':20s} {'合约':>6s} {'N':>5s} {'r':>8s} {'胜率':>7s}")
        for b in best[:10]:
            mark = " ⭐" if b["is_citic"] else ""
            print(f"  {b['member']:20s} {b['code']:>6s} {b['n']:>5d} {b['r']:>+8.3f} {b['hit']:>6.1%}{mark}")
    
    # ── 中信总结 ──
    print(f"\n{'='*90}")
    print(f"  🔍 中信期货领先性结论")
    print(f"{'='*90}")
    
    for code, cn_name in PRODUCTS:
        if "中信期货(代客)" not in all_results: continue
        if code not in all_results["中信期货(代客)"]: continue
        leads = all_results["中信期货(代客)"][code]
        print(f"\n  {cn_name}({code}):")
        for off in [0, 1, 2, 3, 5, 10]:
            if off in leads:
                ld = leads[off]
                label = f"T+{off}" if off > 0 else "同步(T+0)"
                quality = "🟢 有预测力" if ld["hit_rate"] > 0.55 else ("🔴 反向" if ld["hit_rate"] < 0.45 else "⚪ 无预测力")
                best_dir = "偏空更准" if ld["bear_rate"] > ld["bull_rate"] + 0.05 else ("偏多更准" if ld["bull_rate"] > ld["bear_rate"] + 0.05 else "多空均衡")
                print(f"    {label:12s}: r={ld['r']:+7.3f}  胜率={ld['hit_rate']:.1%}  {quality}  {best_dir}")
        if -1 in leads:
            ld = leads[-1]
            follow = "🔴 追涨杀跌" if ld["r"] > 0.15 else ("🟢 逆势交易" if ld["r"] < -0.15 else "⚪ 独立决策")
            print(f"    跟随性      : r={ld['r']:+7.3f}  {follow}")
    
    print(f"\n  ⚠️ 注:")
    print(f"    领先性 = T日机构信号方向 × T+N日指数涨跌方向")
    print(f"    胜率 = 方向一致的天数占比")
    print(f"    正r = 机构方向与未来走势正相关（有预测力）")
    print(f"    负r = 机构方向与未来走势负相关（反向指标）")
    print(f"    跟随性: 正r = 机构追涨杀跌, 负r = 机构逆向布局\n")


if __name__ == "__main__":
    days = 250
    for i, arg in enumerate(sys.argv[1:]):
        if arg.isdigit():
            days = int(arg)
        elif arg == "--top":
            pass  # 默认显示TOP30
    backtest(days)
