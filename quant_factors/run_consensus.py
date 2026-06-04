#!/usr/bin/env python3
"""Master script: runs the full consensus pipeline end-to-end.

Usage:
    python run_consensus.py [symbol] [--date YYYY-MM-DD] [--no-open]

Default: BTCUSDT, latest date, opens HTML in browser.
"""
import sys, os, json, argparse, subprocess, time
import numpy as np
import pandas as pd
from data_fetcher import detect_asset_type, fetch_ohlc, a_share_to_yahoo, hk_stock_to_yahoo, CN_FUTURES

# Auto-detect repo root
QF = f'{BASE}/quant_factors'
sys.path.insert(0, QF)

def step(name):
    print(f'\n{"="*60}\n  {name}\n{"="*60}')

def main():
    # Detect repository root (parent of quant_factors)
    import pathlib
    BASE = str(pathlib.Path(__file__).parent.parent.resolve())

    parser = argparse.ArgumentParser(description='Consensus Pipeline')
    parser.add_argument('symbol', nargs='?', default='BTCUSDT', help='Symbol (BTCUSDT/ETHUSDT/AAPL/ES=F/^GSPC ...)')
    parser.add_argument('--date', default=None, help='Snapshot date (YYYY-MM-DD), default=latest')
    parser.add_argument('--no-open', action='store_true', help='Skip opening HTML in browser')
    parser.add_argument('--refresh-ohlc', action='store_true', help='Re-download OHLC from source')
    parser.add_argument('--fun', action='store_true', help='Also run fundamental analysis after consensus')
    args = parser.parse_args()

    raw_symbol = args.symbol.upper().strip()
    asset_type = detect_asset_type(raw_symbol)

    # ── Supply chain view (概念板块/产业链名称时自动输出) ──
    if asset_type in ('cn_concept', 'cn_sw_industry'):
        try:
            from supply_chain import print_supply_chain as _sc
            _sc(raw_symbol)
        except ImportError:
            pass
        except Exception as e:
            print(f'  [supply_chain] {e}')


    # Normalize symbols to match stored keys in ohlc_daily.json / features panel
    symbol = raw_symbol
    if asset_type == 'crypto':
        if not any(raw_symbol.endswith(suf) for suf in ('USDT','USD','BUSD','USDC')):
            symbol = raw_symbol + 'USDT'
    elif asset_type == 'a_share':
        symbol = a_share_to_yahoo(raw_symbol)  # 600519 → 600519.SS
    elif asset_type == 'hk_stock':
        symbol = hk_stock_to_yahoo(raw_symbol)  # 700 → 0700.HK
    elif asset_type == 'cn_future':
        symbol = f'CN_{raw_symbol}'  # IF → CN_IF
    elif asset_type == 'cn_concept':
        symbol = raw_symbol  # keep Chinese name as-is
    elif asset_type == 'cn_sw_industry':
        symbol = f'SW_{raw_symbol.upper().replace(".SI","")}'  # 801080 → SW_801080
    # equity: keep as-is

    # ============================================================
    # Step 1: Optionally refresh OHLC
    # ============================================================
    if args.refresh_ohlc:
        step('1/6 Refreshing OHLC')
        ohlc = json.load(open(f'{BASE}/ohlc_daily.json')) if os.path.exists(f'{BASE}/ohlc_daily.json') else {}

        if asset_type == 'crypto':
            # Refresh all crypto symbols + the requested one
            syms = list(set(['BTCUSDT','ETHUSDT','SOLUSDT','DOGEUSDT', raw_symbol]))
            new_data = fetch_ohlc(syms)
            ohlc.update(new_data)
        else:
            # Pass raw code so data_fetcher can route correctly (Tencent for A-shares, Yahoo for HK)
            fetch_sym = raw_symbol
            new_data = fetch_ohlc([fetch_sym])
            ohlc.update(new_data)

        # Also refresh macro (always useful)
        macro = json.load(open(f'{BASE}/macro_daily.json')) if os.path.exists(f'{BASE}/macro_daily.json') else {}
        macro_syms = ['DX-Y.NYB','GC=F','^TNX','^GSPC']
        macro_names = ['DXY','GOLD','US2Y','SPX']
        macro_data = fetch_ohlc(macro_syms)
        for ysym, name in zip(macro_syms, macro_names):
            if ysym in macro_data:
                macro[name] = macro_data[ysym]
                print(f'  macro {name}: {len(macro_data[ysym])} candles')
        with open(f'{BASE}/macro_daily.json','w') as f:
            json.dump(macro, f, indent=2)

        with open(f'{BASE}/ohlc_daily.json','w') as f:
            json.dump(ohlc, f, indent=2)
        print('  OHLC refreshed.')
    else:
        step('1/6 Using cached OHLC (use --refresh-ohlc to update)')

    # ============================================================
    # Step 2: Feature engine
    # ============================================================
    step('2/6 Computing features')
    from feature_engine import build_panel, BASE as FE_BASE
    panel = build_panel()
    panel.to_parquet(f'{QF}/features.parquet')
    print(f'  features: {panel.shape}')

    # ============================================================
    # Step 3: Factor evaluation
    # ============================================================
    step('3/6 Evaluating 87 factors')
    from capabilities import CAP_REGISTRY
    features = pd.read_parquet(f'{QF}/features.parquet')
    factor_cols_set = set()

    def run_factors(feats):
        out = {}
        for cid, meta in CAP_REGISTRY.items():
            try:
                res = meta['fn'](feats)
                score = res.score if hasattr(res,'score') else (res.get('score',0) if isinstance(res,dict) else res)
                if hasattr(score,'__len__') and len(score)==len(feats):
                    out[cid] = np.asarray(score, dtype=float)
                else:
                    out[cid] = np.full(len(feats), float(score) if np.isscalar(score) else 0.0)
            except:
                out[cid] = np.zeros(len(feats))
            factor_cols_set.add(cid)
        return pd.DataFrame(out, index=feats.index)

    all_factors = []
    for sym in features.index.get_level_values(0).unique():
        sub = features.loc[sym].copy()
        fac = run_factors(sub)
        fac['symbol'] = sym
        fac['fwd_1d'] = sub['fwd_ret_1d']
        fac['fwd_7d'] = sub['fwd_ret_7d']
        fac['fwd_30d'] = sub['fwd_ret_30d']
        all_factors.append(fac)
    factors_panel = pd.concat(all_factors)
    factors_panel.to_parquet(f'{QF}/factors.parquet')
    print(f'  factors: {factors_panel.shape}, {len(factor_cols_set)} caps evaluated')

    # ============================================================
    # Step 4-5: Consensus (trader-based for crypto, factor-based for equity)
    # ============================================================
    if asset_type == 'crypto':
        step('4/6 Computing trader composites')
        subprocess.run([sys.executable, f'{QF}/trader_composite.py'], capture_output=True, text=True, timeout=120,
                       env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
        trader_ic = pd.read_csv(f'{QF}/trader_composite_ic.csv')
        pos = (trader_ic['ic_30d'] > 0).sum()
        neg = (trader_ic['ic_30d'] < 0).sum()
        strong = (trader_ic['ic_30d'].abs() > 0.1).sum()
        print(f'  traders: {len(trader_ic)} | pos IC: {pos} | neg IC: {neg} | |IC|>0.1: {strong}')

        step('5/6 Building consensus snapshot')
        cp = subprocess.run([sys.executable, f'{QF}/consensus_now.py'], capture_output=True, text=True, timeout=60,
                             env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
        if cp.returncode != 0:
            print(f'  [error] consensus_now.py failed (rc={cp.returncode})')
            print(f'  stderr: {cp.stderr[-500:]}')
            sys.exit(1)
        snap = json.load(open(f'{QF}/consensus_snapshot.json'))
        cons = snap['consensus']
        eq = cons['equal_weight']
        print(f'  Long: {eq["long"]} | Short: {eq["short"]} | Neutral: {eq["neutral"]}')
        print(f'  Trust-adjusted bias: {cons["trust_adjusted"]:+.3f}')
        print(f'  Firing factors: {len(snap["firing_factors"])}')

        step('6/6 Rendering Plotly HTML')
        subprocess.run([sys.executable, f'{QF}/render_consensus.py'], capture_output=True, text=True, timeout=60,
                       env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
        html_path = f'{QF}/consensus_snapshot.html'
        print(f'  saved {html_path}')
    else:
        # ── Equity: factor-based synthetic consensus ──
        step('4/5 Building factor-based consensus (equity)')

        # Extract factors for the target symbol
        sym_factors = factors_panel[factors_panel['symbol'] == symbol].sort_index()
        sym_features = features.loc[symbol].sort_index() if symbol in features.index.get_level_values(0) else None

        if sym_features is None or len(sym_factors) == 0:
            print(f'  [error] No data for {symbol} in features panel')
            sys.exit(1)

        latest_date = sym_features.index[-1]
        latest_close = float(sym_features.iloc[-1]['close'])
        factor_cols = [c for c in sym_factors.columns if c.startswith('cap_') or c.startswith('emg_') or c.startswith('wyckoff_')]
        latest_factors = sym_factors.iloc[-1][factor_cols]
        firing_series = latest_factors[latest_factors.abs() > 0.05].sort_values()

        # Factor IC from backtest (use IC from crypto as proxy — most are technical)
        factor_ic = {}
        try:
            ic_csv = pd.read_csv(f'{QF}/ic_results.csv', index_col=0)
            for cid in firing_series.index:
                if cid in ic_csv.index:
                    factor_ic[cid] = float(ic_csv.loc[cid, 'ic_30d'])
        except:
            pass

        # Compute factor-weighted bias
        total_weight = 0.0
        weighted_sum = 0.0
        longs = shorts = 0
        firing_list = []
        for cid, score in firing_series.items():
            w = abs(factor_ic.get(cid, 0.05))  # default small weight
            weighted_sum += score * w
            total_weight += w
            if score > 0: longs += 1
            else: shorts += 1
            firing_list.append({'id': cid, 'score': float(score)})

        trust_adjusted = weighted_sum / total_weight if total_weight > 0 else 0.0

        # Build consensus snapshot in same JSON format
        snap = {
            'date': str(latest_date.date()),
            'btc_price': latest_close,  # keep key name for compatibility; actually asset price
            'symbol': symbol,
            'asset_type': asset_type,
            'btc_features': {
                'rsi14': float(sym_features.iloc[-1].get('rsi14', 0)),
                'adx14': float(sym_features.iloc[-1].get('adx14', 0)),
                'price_above_ma200': bool(sym_features.iloc[-1].get('price_above_ma200', False)),
                'ma50_above_ma200': bool(sym_features.iloc[-1].get('ma50_above_ma200', False)),
            },
            'firing_factors': firing_list,
            'consensus': {
                'equal_weight': {'long': longs, 'short': shorts, 'neutral': 0, 'mean_signal': trust_adjusted},
                'ic_positive_weighted': trust_adjusted,
                'trust_adjusted': trust_adjusted,
            },
            'by_school': {},
            'traders': [],  # no trader data for equity
            'note': 'Factor-based synthetic consensus (no KOL trader profiles for this asset)',
        }
        with open(f'{QF}/consensus_snapshot.json', 'w') as f:
            json.dump(snap, f, ensure_ascii=False, indent=2)

        cons = snap['consensus']
        eq = cons['equal_weight']
        print(f'  Factors firing: {len(firing_list)} ({longs} long / {shorts} short)')
        print(f'  Factor-weighted bias: {trust_adjusted:+.3f}')
        print(f'  saved consensus_snapshot.json')

    # ============================================================
    # Summary
    # ============================================================
    price = snap['btc_price']
    firing = snap['firing_factors']
    longs = [f for f in firing if f['score'] > 0]
    shorts = [f for f in firing if f['score'] < 0]

    print(f'\n{"="*60}')
    sym_label = snap.get('symbol', symbol)
    print(f'  CONSENSUS SUMMARY — {snap["date"]} | {sym_label} @ ${price:,.2f}')
    print(f'{"="*60}')
    print(f'  触发因子: {len(firing)} ({len(longs)} long / {len(shorts)} short)')
    if asset_type == 'crypto':
        print(f'  99 交易员: L={eq["long"]} S={eq["short"]} N={eq["neutral"]}')
    print(f'  Trust-adjusted bias: {cons["trust_adjusted"]:+.3f}')
    bias_label = 'BEARISH' if cons['trust_adjusted'] < -0.01 else 'BULLISH' if cons['trust_adjusted'] > 0.01 else 'NEUTRAL'
    print(f'  Verdict: {bias_label}')

    if asset_type == 'crypto' and snap.get('traders'):
        aligned = sorted(snap['traders'], key=lambda t: -(t.get('ic_30d') or 0))[:5]
        print(f'\n  Top 5 high-IC traders:')
        for t in aligned:
            sig = t['signal_now']
            arrow = 'LONG' if sig > 0.03 else 'SHRT' if sig < -0.03 else '----'
            print(f'    [{arrow}] @{t["handle"][:20]:20s} IC={t["ic_30d"]:+.2f} signal={sig:+.3f}')
    else:
        note = snap.get('note', '')
        if note:
            print(f'\n  {note}')

    # ── Optional: fundamental analysis ──
    if args.fun:
        print(f'\n{"="*60}')
        print(f'  FUNDAMENTAL ANALYSIS (--fun)')
        print(f'{"="*60}')
        try:
            subprocess.run([sys.executable, f'{QF}/fundamental_engine.py', raw_symbol],
                           env={**os.environ, 'PYTHONIOENCODING': 'utf-8'},
                           capture_output=False, timeout=60)
        except Exception as e:
            print(f'  [warn] fundamental engine failed: {e}')

        # Also show sector heat + analyst sentiment for A-shares
        if asset_type in ('a_share', 'hk_stock'):
            print(f'\n{"="*60}')
            print(f'  SECTOR HEAT MAP')
            print(f'{"="*60}')
            # Read from cache (populated by go.py on user's machine)
            cache_file = f'{BASE}/sector_heat_cache.json'
            try:
                if os.path.exists(cache_file):
                    with open(cache_file, 'r', encoding='utf-8') as f:
                        heat_data = json.load(f)
                    updated = heat_data.get('updated', 'unknown')
                    concepts = heat_data.get('concepts', [])
                    industries = heat_data.get('industries', [])
                    print(f'  📅 缓存时间: {updated}')
                    if concepts:
                        print(f"\n  📈 概念板块 TOP {len(concepts)}:")
                        for c in concepts:
                            arrow = '🔴' if c['change_pct'] < 0 else '🟢'
                            print(f"    {arrow} {c['name']:10s} {c['change_pct']:+6.2f}%")
                    if industries:
                        print(f"\n  📊 行业板块 TOP {len(industries)}:")
                        for ind in industries:
                            arrow = '🔴' if ind['change_pct'] < 0 else '🟢'
                            print(f"    {arrow} {ind['name']:10s} {ind['change_pct']:+6.2f}%")
                    if not concepts and not industries:
                        print(f'  ⚠️ 缓存为空，等待 go.py 刷新')
                else:
                    print(f'  ⚠️ 缓存不存在，请启动 go.py')
            except Exception as e:
                print(f'  [warn] sector heat cache: {e}')

            # Analyst sentiment for A-shares (read from cache populated by go.py)
            if asset_type == 'a_share':
                print(f'\n{"="*60}')
                print(f'  ANALYST SENTIMENT')
                print(f'{"="*60}')
                cache_dir = f'{BASE}/analyst_cache'
                cache_file = f'{cache_dir}/{raw_symbol}.json'
                try:
                    if os.path.exists(cache_file):
                        with open(cache_file, 'r', encoding='utf-8') as f:
                            result = json.load(f)
                        if result:
                            from analyst_sentiment import print_sentiment_report
                            print_sentiment_report(result)
                        else:
                            print(f'  ⚠️ 暂无研报数据')
                    else:
                        print(f'  ⚠️ 缓存不存在，等待 go.py 刷新 (提交 analyst 任务)')
                except Exception as e:
                    print(f'  [warn] analyst cache: {e}')

    return snap

if __name__ == '__main__':
    main()
