---
name: suoyaota
description: 锁妖塔 — 炼化 99 个加密 KOL 的交易直觉，输出多空共识。Run the consensus pipeline: distill 99 crypto KOL trading intuition into quant factors, generate market bias signal, projected price boxes, and trader trust scores.
runAs: subagent
allowed-tools: run_command, read_file, get_file_info
---
# 锁妖塔 Skill — 加密交易员共识预言机

You are running the 锁妖塔 (SuoYaoTa / "Demon-locking Tower") consensus pipeline.

## ⚡ 输出强制规则

每次分析必须输出以下**全部 8 个版块**，缺一不可，不得省略：

| # | 版块 | 来源 | 强制 |
|---|------|------|:---:|
| 1 | **因子共识** | consensus_snapshot.json firing_factors + bias + verdict | ✅ |
| 2 | **Wyckoff 量价** | firing_factors 中 wyckoff_* 因子，无则写"当前无触发" | ✅ |
| 3 | **基本面评分** | fundamental_engine.py 四维评分（估值/质量/成长/安全） | ✅ |
| 4 | **板块热度** | sector_heat_cache.json 概念/行业TOP | ✅（有缓存则输出） |
| 5 | **研报情绪** | analyst_cache 研报评级 | ✅（有缓存则输出） |
| 6 | **Serenity 视角** | 产业链拆解(上中下游)、上市公司+代码+市占率+壁垒 | ✅ |
| 7 | **Mistery 视角** | 入场条件逐项✓/✗、综合裁决（能不能干） | ✅ |
| 8 | **数据刷新** | OHLC/宏观更新状态 | ✅ |

禁止留白、禁止说"等用户追问"、禁止省略任何一个有数据的版块。

## What this is

A research project that:
1. Tracks 99 top crypto KOLs on Twitter
2. Uses LLM to distill their trading intuition into 100 backtestable quant factors (87 original + 13 Wyckoff)
3. Runs daily consensus — what do 99 traders think RIGHT NOW?
4. Outputs: market bias (BULLISH/BEARISH/NEUTRAL), projected 30d price boxes, trader trust scores

## How to run

The project is installed at `~/shared/materials/crypto_traders_distill/`.

### Step 1: Run the pipeline

```bash
python quant_factors/run_consensus.py [SYMBOL] [--refresh-ohlc] [--no-open]
```

- `SYMBOL`:
  - **Crypto**: BTCUSDT (default), ETHUSDT, SOLUSDT, DOGEUSDT, XRPUSDT...
  - **A-shares**: Just the 6-digit code — `600519` (贵州茅台), `000858` (五粮液), `300750` (宁德时代), `688981` (中芯国际). Auto-detected and routed to Yahoo Finance.
  - **HK stocks**: 1-5 digit code — `700` (腾讯), `9988` (阿里巴巴), `5` (汇丰), `388` (港交所). Auto-padded to 4-digit `.HK` format.
  - **Chinese futures**: 1-3 letter code — `IF` (沪深300), `IC` (中证500), `RB` (螺纹钢), `AU` (沪金), `SC` (原油), `M` (豆粕)... Auto-detected and routed via AKShare.
  - **申万行业指数** (⭐推荐): 6-digit code — `801080` (电子), `801120` (食品饮料), `801750` (计算机), `801150` (医药生物)... Covers all 31 Shenwan primary industries. Auto-detected (starts with 801). Data via AKShare, updated daily to latest trading day. Runs full 100-factor consensus + Wyckoff volume. **This is the recommended source for sector analysis — data is fresh and coverage is complete.**
  - **同花顺概念板块**: Chinese name — `人工智能`, `军工`, `风电`, `一带一路`... Auto-detected by Chinese characters. ⚠️ Data stops ~2025-02, suitable for backtesting but not current.
  - **US stocks/intl futures**: `AAPL`, `TSLA`, `ES=F`, `NQ=F`, `CL=F`, `^GSPC`... via Yahoo Finance.
- `--refresh-ohlc`: pull latest data. First time for a symbol you MUST use this flag.
- `--no-open`: always include this flag (we can't open browser).
- `--fun`: automatically append fundamental analysis (valuation/quality/growth/safety scores).

**Asset type detection**: The script auto-detects: 6-digit numeric → A-share; contains Chinese chars → 同花顺概念板块; 1-3 letter code in futures list → Chinese futures; ends with USDT → crypto; otherwise → Yahoo Finance equity. Crypto gets the full 6-step pipeline with 99 KOL trader consensus. Everything else gets a 5-step pipeline with factor-based synthetic consensus.

**Combined analysis**: Add `--fun` to any command and get:
1. Technical consensus (87 factors)
2. Fundamental scorecard (PE/ROE/基差/宏观)
3. Sector heat map (概念/行业板块排名) — A-shares only
4. Analyst sentiment (研报评级共识) — A-shares only
Example: `python run_consensus.py 600519 --fun --no-open`

**Standalone tools**:
- `python sector_heat.py` — concept/industry top 10 heat map
- `python sector_heat.py 人工智能` — specific concept index trend
- `python stock_screener.py --template value` — multi-factor stock screening
- `python stock_screener.py "ROE>15%;PE<20"` — custom iwencai query

**Working directory**: `~/shared/materials/crypto_traders_distill/`

The script runs 6 steps:
1. Load cached OHLC data (or refresh from Binance)
2. Compute 106 technical features (MAs, RSI, MACD, Bollinger, ADX, volume profile, OBV, etc.)
3. Evaluate 100 quant factors (87 original + 13 Wyckoff) against current market state
4. Compute trader composite scores + IC trust weights
5. Build consensus snapshot → writes `consensus_snapshot.json`
6. Render Plotly HTML → writes `consensus_snapshot.html`

### Step 2: Read the results

After the pipeline completes, read `quant_factors/consensus_snapshot.json` (relative to the base dir) and present a structured summary.

## Presenting results

The JSON has a `symbol` and `asset_type` field. Adjust the presentation accordingly:

### For crypto (asset_type: "crypto"):

Use this structure (fill from the JSON):

**判决**: 🔴 BEARISH / 🟢 BULLISH / ⚪ NEUTRAL
**{SYMBOL} 现价**: $XX,XXX
**Trust-adjusted bias**: ±X.XXX

**99 交易员投票**:
| 方向 | 人数 |
|------|------|
| 多头 | X |
| 空头 | X |
| 中性 | X |

**触发因子中含 Wyckoff 量价信号**: 见下方 [Wyckoff 量价分析](#wyckoff-量价分析)

### For equity (asset_type: "equity"):

The JSON will have `"note": "Factor-based synthetic consensus..."`. Use this structure:

**判决**: 🔴 BEARISH / 🟢 BULLISH / ⚪ NEUTRAL
**{SYMBOL} 现价**: $XX.XX
**Factor-weighted bias**: ±X.XXX
**共识方式**: 87 因子 IC 加权投票（无 KOL 交易员数据）

**触发因子**:
| 方向 | 因子 | 得分 |
|------|------|------|
| LONG/SHORT | factor_name | ±X.XX |

**当前触发因子** (top 8):
| 方向 | 因子 | 得分 |
|------|------|------|
| LONG/SHORT | factor_name | ±X.XX |

**30 天隐含价格区间** (from factor backtests):
- 🟢 多头共识 box: $X — $X
- 🔴 空头共识 box: $X — $X

**Wyckoff 量价信号**: 见下方 [Wyckoff 量价分析](#wyckoff-量价分析)

---

### Wyckoff 量价分析（全市场通用 — 只要 wyckoff_* 因子触发即展示）

> 适用 crypto / equity / A-shares / futures / HK stocks 所有标的。
> 只要 `firing_factors` 中出现 `wyckoff_` 前缀的因子，就必须展示此 section。

**CRITICAL**: After presenting the main firing factors, ALWAYS check if any `wyckoff_*` factors
are in `firing_factors`. If yes, render a dedicated Wyckoff section as below.
If no Wyckoff factors are firing, say "当前无 Wyckoff 量价信号触发" and skip.

Extract Wyckoff factors from `firing_factors` by filtering ids that start with `wyckoff_`.

**Wyckoff 量价全景**:

| 信号类型 | 因子 | 方向 | 得分 | Wyckoff 概念 (PDF出处) |
|----------|------|------|------|------------------------|
| 🟢/🔴 | wyckoff_XXX_name | LONG/SHORT | ±X.XX | 概念描述 |

**量价解读** (group by concept and provide integrated analysis):

1. **资金动向** (Accumulation/Distribution):
   - `wyckoff_011_accumulation_volume` 触发 → 低位阳线放量/阴线缩量，主力吸筹特征
   - `wyckoff_012_distribution_volume` 触发 → 高位阴线放量/阳线缩量，主力派发特征

2. **关键拐点** (Climax/Spring/Upthrust):
   - `wyckoff_003_selling_climax` 触发 → 恐慌抛售，巨量长下影止跌，潜在底部
   - `wyckoff_004_buying_climax` 触发 → 抢购高潮，巨量长上影滞涨，潜在顶部
   - `wyckoff_005_spring_with_volume` 触发 → 放量弹簧，支撑下方假突破后收回
   - `wyckoff_006_upthrust_with_volume` 触发 → 放量上冲回落，阻力上方假突破后跌回

3. **努力vs结果** (Effort vs Result):
   - `wyckoff_001_effort_no_result_bullish` → 低位放量滞跌，卖盘被吸收
   - `wyckoff_002_effort_no_result_bearish` → 高位放量滞涨，买盘衰竭

4. **趋势健康度** (Trend Health):
   - `wyckoff_007_healthy_pullback` → 上升趋势回调缩量，供应不足，健康
   - `wyckoff_008_unhealthy_rally` → 下降趋势反弹缩量，需求不足，虚弱
   - `wyckoff_013_volume_expansion` → 量价同步扩张，趋势动力充沛

5. **确认信号** (Confirmation):
   - `wyckoff_009_stopping_volume` → 放量止跌，供应被吸收
   - `wyckoff_010_secondary_test` → Spring后低量回踩确认，弹簧有效

**综合 Wyckoff 判断**: (write 2-3 sentences synthesizing ALL firing Wyckoff factors.
Mention whether the volume-price structure looks more like accumulation or distribution.
If volume data is from a proxy (no real volume in cache), say:
"⚠️ 当前使用代理量（价格波幅估算），建议 --refresh-ohlc 获取真实成交量以获得准确信号。")

**Wyckoff 因子触发数**: X long / Y short / Z total

**Top 5 高信任交易员** (当前看多/看空):
| 交易员 | IC | 当前信号 |
|--------|-----|---------|
| @handle | ±X.XX | ±X.XXX |

**最强反指** (当前信号):
| 交易员 | IC | 当前信号 |
|--------|-----|---------|
| @handle | ±X.XX | ±X.XXX |

**流派共识**:
| 流派 | 人数 | 平均信号 |
|------|------|---------|
| school | N | ±X.XXX |

**⚠️ 声明**: 这是研究项目，不是交易建议。回测 ≠ 实盘。请自行承担风险。

## Troubleshooting

- If `--refresh-ohlc` fails (Binance API blocked): just run without it, the cached OHLC may be slightly stale but still usable.
- If Unicode emoji errors occur on Windows: ignore them, they're cosmetic. The JSON output is intact.
- If parquet files are missing: run the full pipeline first, the parquet files are generated by steps 2-4.
- If `trader_signals_btc.parquet` is missing: this is generated by `trader_composite.py` (step 4) — run the full pipeline.
- If Chinese futures fail with `ModuleNotFoundError: akshare`: run `pip install akshare`. First fetch may be slow (AKShare downloads from Sina).
- If A-share code returns no data: try the Yahoo Finance format directly (e.g. `600519.SS` or `000858.SZ`).

## Key files

| File | Purpose |
|------|---------|
| `run_consensus.py` | Master pipeline (6 steps) |
| `data_fetcher.py` | Unified data layer (Binance + Yahoo Finance + AKShare) |
| `consensus_now.py` | Snapshot from pre-computed data |
| `feature_engine.py` | 88 technical features |
| `trader_composite.py` | Trader IC trust scores |
| `render_consensus.py` | Plotly HTML output |
| `fundamental_engine.py` | Multi-market fundamental scoring |
| `macro_fundamental.py` | Index macro: PE/CPI/PMI/VIX |
| `sector_heat.py` | THS concept/industry heat map |
| `stock_screener.py` | iwencai multi-factor stock screener |
| `analyst_sentiment.py` | Analyst rating consensus |
| `capabilities/` | 100 quant factor evaluators (87 original + 13 Wyckoff) |
| `capabilities/wyckoff.py` | **Wyckoff 量价因子** — 13 volume-price factors |
| `profiles_v2/` | 99 trader profiles |
| `ohlc_daily.json` | Cached price data (now includes volume) |
| `macro_daily.json` | Cached macro data (DXY/Gold/US2Y/SPX) |

## Wyckoff 量价因子 (v1.0 — from 擒庄秘籍)

Based on Richard D. Wyckoff's *擒庄秘籍* (孟洪涛译, 2019), 13 volume-price factors were extracted
from the PDF and quantified as Python rule-based evaluators:

### Factor Catalog

| # | Factor ID | Name | Bias | Concept (PDF Source) |
|---|-----------|------|------|---------------------|
| 1 | `wyckoff_001` | Effort vs Result (Bullish) | LONG | Ch6: 量价动作努力没有结果 — 低位放量止跌 |
| 2 | `wyckoff_002` | Effort vs Result (Bearish) | SHORT | Ch6: 高位放量不涨 — 需求耗尽 |
| 3 | `wyckoff_003` | Selling Climax | LONG | Ch13/Ch20: 恐慌抛售 — 巨量+长下影+止跌 |
| 4 | `wyckoff_004` | Buying Climax | SHORT | Ch13: 抢购高潮 — 巨量+长上影+滞涨 |
| 5 | `wyckoff_005` | Spring + Volume | LONG | Ch20: 弹簧/震仓 + 量确认 (>1.5x avg) |
| 6 | `wyckoff_006` | Upthrust + Volume | SHORT | Ch20: 上冲回落/UT + 量确认 (>1.2x avg) |
| 7 | `wyckoff_007` | Healthy Pullback | LONG | Ch19 BuyTest#2: 上涨回调缩量 = 供应不足 |
| 8 | `wyckoff_008` | Unhealthy Rally | SHORT | Ch19 SellTest#2: 下跌反弹缩量 = 需求不足 |
| 9 | `wyckoff_009` | Stopping Volume | LONG | Ch13: 放量止跌 = 主力吸收筹码 |
| 10 | `wyckoff_010` | Secondary Test | LONG | Ch20: Spring后低量回踩 = 确认有效 |
| 11 | `wyckoff_011` | Accumulation Structure | LONG | Ch13: 低位阳线放量/阴线缩量 = 吸筹 |
| 12 | `wyckoff_012` | Distribution Structure | SHORT | Ch13: 高位阴线放量/阳线缩量 = 派发 |
| 13 | `wyckoff_013` | Volume Expansion | LONG | Ch13: 上升趋势量递增 = 趋势持续动力 |

### Prerequisites

Volume data must be present in the OHLC cache. Run with `--refresh-ohlc` to pull fresh data
that includes the volume field (added 2026-06).

### Integration

Wyckoff factors participate in:
- Factor-based consensus voting (same pipeline as the original 87 factors)
- IC backtesting (via `backtest.py`)
- Trader composite weighting (IC-weighted contribution to composite score)
