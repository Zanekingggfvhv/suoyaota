"""
CFFEX 股指期货机构持仓 — 自动抓取 + 分析
数据源: 中国金融期货交易所 官方 XML API
"""
import sys, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from collections import defaultdict

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
CFFEX = "http://www.cffex.com.cn/sj/ccpm"
PRODUCTS = [("IF", "沪深300"), ("IH", "上证50"), ("IC", "中证500"), ("IM", "中证1000")]

# ═══════════════════════════════════════════════
def fetch_xml(product: str, date_str: str) -> str:
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    url = f"{CFFEX}/{dt.year}{dt.month:02d}/{dt.day:02d}/{product}.xml"
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Referer": "http://www.cffex.com.cn/cn/ccpm.html",
        "X-Requested-With": "XMLHttpRequest",
    })
    return urllib.request.urlopen(req, timeout=15).read().decode("utf-8")

# ═══════════════════════════════════════════════
def parse_positions(xml_text: str) -> dict:
    """
    CFFEX XML 结构:
      datatypeid=1: 成交量排名
      datatypeid=2: 持买单量排名 (long)
      datatypeid=0: 持卖单量排名 (short) — 经对照验证
    每个合约有独立的 top-20 排名
    返回按会员汇总(当月合约): {name: {long, long_chg, short, short_chg}}
    """
    root = ET.fromstring(xml_text)
    instruments = sorted({d.findtext("instrumentid","") for d in root.findall("data")})
    front_month = instruments[0]  # 当月合约

    members = defaultdict(lambda: {"long": 0, "long_chg": 0, "short": 0, "short_chg": 0})

    for data in root.findall("data"):
        if data.findtext("instrumentid") != front_month:
            continue
        if int(data.findtext("rank", "999")) > 20:
            continue

        dtype = data.findtext("datatypeid", "")
        name = data.findtext("shortname", "")
        vol = int(float(data.findtext("volume", "0") or 0))
        var = int(float(data.findtext("varvolume", "0") or 0))

        if dtype == "2":  # 持买单量(long)
            members[name]["long"] = vol
            members[name]["long_chg"] = var
        elif dtype == "0":  # 持卖单量(short)
            members[name]["short"] = vol
            members[name]["short_chg"] = var

    return dict(members), front_month

# ═══════════════════════════════════════════════
def calc_summary(data: dict) -> dict:
    """
    从解析的持仓数据计算汇总指标
    返回: {all_net, all_op, all_total_chg, citic_net, citic_op, citic_total_chg}
    """
    all_long_chg = 0
    all_short_chg = 0
    all_total_vol = 0
    citic_long_chg = 0
    citic_short_chg = 0
    citic_total_vol = 0

    for name, m in data.items():
        all_long_chg += m["long_chg"]
        all_short_chg += m["short_chg"]
        all_total_vol += m["long"] + m["short"]
        if "中信" in name:
            citic_long_chg += m["long_chg"]
            citic_short_chg += m["short_chg"]
            citic_total_vol += m["long"] + m["short"]

    all_net = all_long_chg - all_short_chg
    citic_net = citic_long_chg - citic_short_chg

    def fmt(val):
        if val > 0: return f"+多{val}手"
        if val < 0: return f"+空{-val}手"
        return "+多0手"

    return {
        "all_net": fmt(all_net),
        "all_net_raw": all_net,
        "all_total_vol": all_total_vol,
        "citic_net": fmt(citic_net),
        "citic_net_raw": citic_net,
        "citic_total_vol": citic_total_vol,
    }

# ═══════════════════════════════════════════════
def fetch_and_summarize(date_str: str) -> tuple:
    """
    抓取并汇总指定日期的所有产品数据
    返回: (summary_dict, member_detail_dict)
    summary: {code: {name, all_net, all_op, citic_net, citic_op, front_month}}
    member_detail: {code: {member_name: {long_chg, short_chg, net_chg}}}
    """
    result = {}
    member_result = {}
    for code, cn_name in PRODUCTS:
        try:
            xml = fetch_xml(code, date_str)
            data, fm = parse_positions(xml)
            summary = calc_summary(data)

            # 保存逐会员数据 (用于高胜率机构追踪)
            member_result[code] = {}
            for name, m in data.items():
                member_result[code][name] = {
                    "long_chg": m["long_chg"],
                    "short_chg": m["short_chg"],
                    "net_chg": m["long_chg"] - m["short_chg"],
                }

            # 计算 加仓/减仓: 与前一交易日对比总持仓
            prev_date = find_prev_trading_day(date_str)
            try:
                prev_xml = fetch_xml(code, prev_date)
                prev_data, _ = parse_positions(prev_xml)
                prev_summary = calc_summary(prev_data)
                all_op = "加仓" if summary["all_total_vol"] >= prev_summary["all_total_vol"] else "减仓"
                citic_op = "加仓" if summary["citic_total_vol"] >= prev_summary["citic_total_vol"] else "减仓"
            except:
                # 如果拿不到前一天数据，根据净变化方向推测
                all_op = "加仓" if abs(summary["all_net_raw"]) > 0 else "持平"
                citic_op = "加仓" if abs(summary["citic_net_raw"]) > 0 else "持平"

            result[code] = {
                "name": cn_name,
                "all_net": summary["all_net"],
                "all_op": all_op,
                "citic_net": summary["citic_net"],
                "citic_op": citic_op,
                "front_month": fm,
            }
        except Exception as e:
            pass  # 非交易日静默跳过

    return result, member_result

# ═══════════════════════════════════════════════
def find_prev_trading_day(date_str: str) -> str:
    """找上一个交易日"""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    for _ in range(10):
        dt = dt - timedelta(days=1)
        candidate = dt.strftime("%Y-%m-%d")
        if dt.weekday() < 5:  # Mon-Fri
            return candidate
    return date_str

# ═══════════════════════════════════════════════
def print_analysis(data: dict, member_detail: dict = None):
    """输出分析结果"""
    from cffex_analysis import analyze
    print(analyze(data, member_detail))

# ═══════════════════════════════════════════════
if __name__ == "__main__":
    date_str = sys.argv[1] if len(sys.argv) > 1 else datetime.now().strftime("%Y-%m-%d")

    print(f"📡 CFFEX 股指期货持仓 — {date_str}")
    print(f"   数据源: 中国金融期货交易所 (cffex.com.cn)")
    print(f"   计算: 当月合约前20名, dt2=持买单量, dt0=持卖单量")
    print()

    data, member_detail = fetch_and_summarize(date_str)

    if not data:
        print("❌ 获取失败 — 可能为非交易日")
        sys.exit(1)

    for code in ["IH", "IF", "IC", "IM"]:
        if code not in data:
            continue
        d = data[code]
        print(f"{d['name']}\t{d['all_net']}\t{d['all_op']}\t{d['citic_net']}\t{d['citic_op']}\t[{d['front_month']}]")

    # 运行分析
    print()
    try:
        print_analysis(data, member_detail)
    except ImportError:
        print("(cffex_analysis.py 未找到)")
