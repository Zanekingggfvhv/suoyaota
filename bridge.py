#!/usr/bin/env python3
"""
桥接脚本 v2 — 锁妖塔共识 + CFFEX 机构持仓 + 基本面 + 板块热度 + Mistery 量化
用法: python bridge.py [SYMBOL] [DATE]
      python bridge.py IF
      python bridge.py 600519
      python bridge.py BTCUSDT
"""
import sys, os, json, subprocess
from datetime import datetime

# 路径配置
BASE = os.path.dirname(os.path.abspath(__file__))
SUOYAOTA_DIR = os.path.dirname(os.path.abspath(__file__))
QUANT_DIR = os.path.join(SUOYAOTA_DIR, "quant_factors")
SNAPSHOT = os.path.join(QUANT_DIR, "consensus_snapshot.json")

SYMBOL = sys.argv[1] if len(sys.argv) > 1 else "IF"
DATE = sys.argv[2] if len(sys.argv) > 2 else datetime.now().strftime("%Y-%m-%d")

print("=" * 60)
print(f"  Bridge v2 — 锁妖塔 × CFFEX × 基本面 × 板块 × Mistery")
print(f"  标的: {SYMBOL} | 日期: {DATE}")
print("=" * 60)

all_signals = {}  # 收集所有信号

# ── 1. 锁妖塔共识 ──
print(f"\n📊 [1/5] 锁妖塔因子共识")
try:
    r = subprocess.run(
        [sys.executable, os.path.join(QUANT_DIR, "run_consensus.py"), SYMBOL, "--no-open"],
        capture_output=True, text=True, timeout=120, cwd=SUOYAOTA_DIR,
    )
    for line in r.stdout.split("\n"):
        if "Verdict" in line or "bias" in line or "firing" in line.lower():
            print(f"  {line.strip()}")
    if r.returncode != 0:
        print(f"  [lock] 可能无缓存，可用 --refresh-ohlc")
except Exception as e:
    print(f"  [lock] 运行失败: {e}")

# ── 2. 共识解析 + 基本面 + Mistery ──
print(f"\n📊 [2/5] 多维度分析")
try:
    with open(SNAPSHOT, "r", encoding="utf-8") as f:
        snap = json.load(f)
    
    bias = snap.get("consensus", {}).get("trust_adjusted", 0)
    verdict = "BULLISH" if bias > 0.15 else ("BEARISH" if bias < -0.15 else "NEUTRAL")
    factors = snap.get("firing_factors", [])
    wyckoff = [f for f in factors if f["id"].startswith("wyckoff_")]
    
    print(f"  锁妖塔: {verdict} (bias={bias:+.3f})")
    print(f"  因子: {len(factors)}触发 ({sum(1 for f in factors if f['score']>0)}多/{sum(1 for f in factors if f['score']<0)}空)")
    if wyckoff:
        print(f"  Wyckoff: {len(wyckoff)}个")
    
    all_signals['consensus_bias'] = bias
    all_signals['consensus_verdict'] = verdict
    
    # ── 基本面 (对A股标的) ──
    try:
        r2 = subprocess.run(
            [sys.executable, os.path.join(QUANT_DIR, "fundamental_engine.py"), SYMBOL, "--json"],
            capture_output=True, text=True, timeout=30, cwd=SUOYAOTA_DIR,
        )
        if r2.returncode == 0 and r2.stdout:
            import re
            json_match = re.search(r'\{.*\}', r2.stdout, re.DOTALL)
            if json_match:
                fund = json.loads(json_match.group())
                score = fund.get('overall', 50)
                print(f"  基本面: {score}/100  "
                      f"估值{fund.get('value',0)} 质量{fund.get('quality',0)}  "
                      f"成长{fund.get('growth',0)} 安全{fund.get('safety',0)}")
                all_signals['fundamental_score'] = score
    except Exception:
        print(f"  基本面: 不可用或非A股标的")
    
    # ── Mistery 量化 ──
    try:
        import akshare as ak, pandas as pd
        from mistery_quantifier import MisteryQuantifier
        
        # 尝试取行情数据
        df = None
        if SYMBOL.isdigit() and len(SYMBOL) <= 6:
            try:
                df_hk = ak.stock_zh_a_hist(symbol=SYMBOL, period='daily',
                                           start_date='20251101', end_date=DATE.replace('-',''),
                                           adjust='qfq')
                if df_hk is not None and len(df_hk) > 20:
                    df = df_hk
            except:
                pass
        
        if df is not None:
            mq = MisteryQuantifier()
            result = mq.analyze(df['收盘'].values, market_bias=bias, sector_heat=0)
            print(f"  Mistery: {result['signal']} (得分:{result['score']})  "
                  f"均线:{result['ma_status']['alignment']}  "
                  f"仓位:{result['position']['level']}")
            all_signals['mistery'] = result
        else:
            # 加密货币用价格
            try:
                prices = snap.get('ohlc', {}).get('close', [])
                if prices and len(prices) > 20:
                    mq = MisteryQuantifier()
                    result = mq.analyze(prices, market_bias=bias, sector_heat=0)
                    print(f"  Mistery: {result['signal']} (得分:{result['score']})")
                    all_signals['mistery'] = result
            except:
                print(f"  Mistery: 行情数据不可用")
    except Exception as e:
        print(f"  Mistery: {str(e)[:40]}")
    
except FileNotFoundError:
    print(f"  ❌ 未找到 {SNAPSHOT}，跳过锁妖塔分析")
    print(f"  请先运行: python run_consensus.py {SYMBOL} --refresh-ohlc --no-open")

# ── 3. CFFEX 机构持仓（仅期货标的） ──
print(f"\n📊 [3/5] CFFEX 机构持仓")
if SYMBOL in ('IF', 'IC', 'IH', 'IM'):
    try:
        r3 = subprocess.run(
            [sys.executable, os.path.join(BASE, 'fetch_cffex.py'), DATE],
            capture_output=True, text=True, timeout=30,
        )
        for line in r3.stdout.split("\n"):
            if any(kw in line for kw in ["上证50", "沪深300", "中证500", "中证1000", "中信"]):
                print(f"  {line.strip()}")
    except Exception as e:
        print(f"  [cffex] 运行失败: {e}")
else:
    print(f"  (非期货标的，跳过 CFFEX)")

# ── 4. 板块热度（仅A股标的） ──
print(f"\n📊 [4/5] 板块热度")
try:
    r4 = subprocess.run(
        [sys.executable, os.path.join(QUANT_DIR, "sector_heat.py")],
        capture_output=True, text=True, timeout=30, cwd=SUOYAOTA_DIR,
    )
    # 提取 TOP 概念
    lines = r4.stdout.split("\n")
    for i, line in enumerate(lines):
        if "概念板块 TOP" in line:
            for l in lines[i+1:i+9]:
                if l.strip():
                    print(f"  {l.strip()}")
            break
except Exception as e:
    print(f"  [sector] 运行失败: {e}")

# ── 5. 综合判定 ──
print(f"\n{'='*60}")
print(f"  🎯 综合判定")
print(f"{'='*60}")

bias_val = all_signals.get('consensus_bias', 0)
fund_val = all_signals.get('fundamental_score', 50)

print(f"  锁妖塔共识: {all_signals.get('consensus_verdict', 'N/A')} (bias={bias_val:+.3f})")

if 'mistery' in all_signals:
    m = all_signals['mistery']
    print(f"  Mistery信号: {m['signal']} | 仓位: {m['position']['level']} ({m['position']['ratio']*100:.0f}%)")
    print(f"  三级共振: {m['resonance']['resonance']} | 均线: {m['ma_status']['alignment']}")

if fund_val < 100:
    print(f"  基本面评分: {fund_val}/100")

# 综合建议
bullish_signals = sum([
    1 if bias_val > 0.15 else 0,
    1 if fund_val >= 60 else 0,
    1 if all_signals.get('mistery', {}).get('score', 0) > 0.1 else 0,
])
bearish_signals = sum([
    1 if bias_val < -0.15 else 0,
    1 if fund_val < 40 else 0,
    1 if all_signals.get('mistery', {}).get('score', 0) < -0.1 else 0,
])

if bullish_signals >= 2:
    print(f"\n  🟢 综合建议: 偏多参与")
elif bearish_signals >= 2:
    print(f"\n  🔴 综合建议: 偏空回避")
else:
    print(f"\n  🟡 综合建议: 观望等待")

print(f"\n  📋 信号明细:")
all_factors = [
    f"锁妖塔={'多' if bias_val>0.15 else '空' if bias_val<-0.15 else '中'}",
    f"基本面={'优' if fund_val>=60 else '差' if fund_val<40 else '中'}",
]
if 'mistery' in all_signals:
    m = all_signals['mistery']
    all_factors.append(f"Mistery={'多' if m['score']>0.1 else '空' if m['score']<-0.1 else '中'}")
    all_factors.append(f"共振={m['resonance']['resonance']}")

print(f"     {' | '.join(all_factors)}")
print()
