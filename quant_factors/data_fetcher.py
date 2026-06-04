#!/usr/bin/env python3
"""Unified data fetcher: Binance (crypto) + Yahoo Finance (stocks/futures/indices/A-shares) + AKShare (Chinese futures).

Outputs the same OHLC format used by ohlc_daily.json and macro_daily.json.
"""
import json, time, urllib.request
from datetime import datetime, timezone

# ── Asset type detection ──────────────────────────────────────────────
CRYPTO_SUFFIXES = ('USDT', 'USD', 'BUSD', 'USDC')

# Chinese futures codes recognized by AKShare (prefix → name)
CN_FUTURES = {
    # CFFEX 股指/国债
    'IF': '沪深300股指', 'IC': '中证500股指', 'IH': '上证50股指', 'IM': '中证1000股指',
    'T': '10年国债', 'TF': '5年国债', 'TS': '2年国债', 'TL': '30年国债',
    # SHFE
    'CU': '沪铜', 'AL': '沪铝', 'ZN': '沪锌', 'PB': '沪铅', 'NI': '沪镍', 'SN': '沪锡',
    'AU': '沪金', 'AG': '沪银', 'RB': '螺纹钢', 'HC': '热卷', 'SS': '不锈钢',
    'RU': '橡胶', 'NR': '20号胶', 'BU': '沥青', 'FU': '燃油', 'LU': '低硫燃油',
    'SP': '纸浆', 'AO': '氧化铝', 'BC': '国际铜', 'SC': '原油',
    # DCE
    'M': '豆粕', 'Y': '豆油', 'A': '豆一', 'B': '豆二', 'P': '棕榈油',
    'C': '玉米', 'CS': '淀粉', 'L': '塑料', 'PP': '聚丙烯', 'V': 'PVC',
    'EG': '乙二醇', 'EB': '苯乙烯', 'PG': '液化气',
    'JM': '焦煤', 'J': '焦炭', 'I': '铁矿石',
    'FB': '纤维板', 'BB': '胶合板', 'RR': '粳米', 'LH': '生猪', 'JD': '鸡蛋',
    # ZCE
    'CF': '棉花', 'SR': '白糖', 'TA': 'PTA', 'MA': '甲醇',
    'FG': '玻璃', 'SA': '纯碱', 'UR': '尿素', 'PF': '短纤', 'CY': '棉纱',
    'OI': '菜油', 'RM': '菜粕', 'RS': '油菜籽',
    'SF': '硅铁', 'SM': '锰硅', 'AP': '苹果', 'CJ': '红枣', 'PK': '花生',
    'WH': '强麦', 'PM': '普麦', 'RI': '早籼稻', 'JR': '粳稻', 'LR': '晚籼稻',
    # GFEX
    'SI': '工业硅', 'LC': '碳酸锂',
}

def detect_asset_type(symbol: str) -> str:
    """Classify a symbol: 'crypto' | 'a_share' | 'cn_future' | 'equity'."""
    s = symbol.upper().strip()

    # Crypto: ends with USDT/USD/BUSD/USDC, or is a known base
    for suffix in CRYPTO_SUFFIXES:
        if s.endswith(suffix):
            return 'crypto'
    if s in ('BTC', 'ETH', 'SOL', 'DOGE', 'XRP', 'BNB', 'ADA', 'AVAX', 'DOT', 'LINK', 'MATIC'):
        return 'crypto'

    # 申万行业指数: 801xxx (一级/二级) or 85xxxx (三级), with optional .SI suffix
    if s.startswith('SW_'):
        return 'cn_sw_industry'
    sw_code = s.replace('.SI', '')
    if sw_code.isdigit() and len(sw_code) == 6 and (sw_code.startswith('801') or sw_code.startswith('85')):
        return 'cn_sw_industry'

    # A-share: pure 6-digit numeric code (600xxx, 000xxx, 300xxx, 688xxx, etc.)
    if s.isdigit() and len(s) == 6:
        return 'a_share'

    # HK stock: 1-5 digit numeric (e.g. 700, 0700, 00700, 9988)
    if s.isdigit() and 1 <= len(s) <= 5:
        return 'hk_stock'

    # Chinese futures: 1-3 uppercase letters matching known codes
    if s.isalpha() and 1 <= len(s) <= 3 and s in CN_FUTURES:
        return 'cn_future'

    # 同花顺概念板块: contains Chinese characters (e.g. 人工智能, 半导体, 军工)
    if any('\u4e00' <= ch <= '\u9fff' or '\u3400' <= ch <= '\u4dbf' for ch in symbol):
        return 'cn_concept'

    # Everything else → Yahoo Finance (US stocks, intl futures, indices, forex)
    return 'equity'


def a_share_to_yahoo(code: str) -> str:
    """Convert a 6-digit A-share code to Yahoo Finance symbol.

    600xxx/601xxx/603xxx/605xxx → .SS (Shanghai)
    000xxx/001xxx/002xxx/003xxx/300xxx/301xxx → .SZ (Shenzhen)
    688xxx → .SS (Shanghai STAR)
    159xxx/16xxxx/18xxxx → .SZ (Shenzhen ETF/LOF)
    50xxxx/51xxxx/56xxxx/58xxxx → .SS (Shanghai ETF/LOF)
    8xx/9xx → .SS (Shanghai B-share)
    2xx → .SZ (Shenzhen B-share)
    """
    c = code.strip()
    first = c[0]
    first3 = c[:3]

    if first == '6':
        return f'{c}.SS'
    elif first in ('0', '3'):
        if first3 == '000':
            # 000xxx could be either — most are SZ, 000001 is SZ
            return f'{c}.SZ'
        return f'{c}.SZ'
    elif first == '6' and first3 == '688':
        return f'{c}.SS'
    elif first == '8' or first == '9':
        return f'{c}.SS'
    elif first == '2':
        return f'{c}.SZ'
    elif first == '1':
        return f'{c}.SZ'   # 159xxx/16xxxx/18xxxx Shenzhen ETF/LOF
    elif first == '5':
        return f'{c}.SS'   # 50xxxx/51xxxx/56xxxx/58xxxx Shanghai ETF/LOF
    # fallback: try Shanghai
    return f'{c}.SS'


def a_share_to_tencent(code: str) -> str:
    """Convert a 6-digit A-share code to Tencent Finance symbol prefix.

    Shanghai: sh600519, sh688981, sh510050, ...
    Shenzhen: sz000858, sz300750, sz159530, ...
    """
    c = code.strip()
    first = c[0]
    first3 = c[:3]

    # Shanghai
    if first == '6':
        return f'sh{c}'   # 600xxx/601xxx/603xxx/605xxx + 688xxx
    elif first == '5':
        return f'sh{c}'   # 50xxxx/51xxxx/56xxxx/58xxxx ETF/LOF
    elif first in ('8', '9'):
        return f'sh{c}'   # B-shares
    # Shenzhen
    elif first in ('0', '3'):
        return f'sz{c}'   # 000xxx-003xxx, 300xxx-301xxx
    elif first == '1':
        return f'sz{c}'   # 159xxx/16xxxx/18xxxx ETF/LOF
    elif first == '2':
        return f'sz{c}'   # B-shares
    # default
    return f'sh{c}'


def fetch_tencent_kline(symbols: list[str], start_date: str = '2024-01-01') -> dict:
    """Fetch A-share daily OHLCV from Tencent Finance (前复权日K线).

    Tencent API is HTTP-based, no auth, no IP ban — ideal for sandbox/cloud envs.
    Stores data under Yahoo-compatible keys (e.g. '000858.SZ', '600519.SS').

    Returns:
        dict[key] -> list[dict] with date/open/high/low/close/volume
    """
    result = {}
    for sym in symbols:
        code = sym.strip()
        tencent_code = a_share_to_tencent(code)
        yahoo_key = a_share_to_yahoo(code)  # Keep .SS/.SZ key format for downstream compat

        # Fetch up to 800 days (API max varies, 800 is safe)
        url = f'http://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={tencent_code},day,,,800,qfq'
        req = urllib.request.Request(url)
        try:
            raw = json.loads(urllib.request.urlopen(req, timeout=15).read())
            stock_data = raw.get('data', {}).get(tencent_code, {})
            # Tencent uses 'qfqday' (前复权) for daily data
            rows = stock_data.get('qfqday') or stock_data.get('day') or []
            if not rows:
                print(f'  [warn] Tencent {tencent_code}: no qfqday/day key')
                continue

            candles = []
            for r in rows:
                if len(r) < 6:
                    continue
                d, o, c, h, l, v = r[0], r[1], r[2], r[3], r[4], r[5]
                try:
                    c_val = float(c)
                    if c_val == 0:
                        continue
                    candles.append({
                        'date': d,
                        'open': float(o),
                        'high': float(h),
                        'low': float(l),
                        'close': c_val,
                        'volume': float(v) if v else 0.0,
                    })
                except (ValueError, TypeError):
                    continue

            if candles:
                # Filter by start_date
                candles = [c for c in candles if c['date'] >= start_date]
                if candles:
                    result[yahoo_key] = candles
                    print(f'  Tencent {tencent_code} ({code}): {len(candles)} candles -> {candles[-1]["date"]}')
                else:
                    print(f'  [warn] Tencent {tencent_code}: all candles before {start_date}')
            else:
                print(f'  [warn] Tencent {tencent_code}: no valid candles parsed')
        except Exception as e:
            print(f'  [warn] Tencent {tencent_code}: {e}')
        time.sleep(0.15)  # Light throttle
    return result


def hk_stock_to_yahoo(code: str) -> str:
    """Convert a HK stock code (any length 1-5) to Yahoo Finance .HK symbol.
    Pads to 4 digits: 700 → 0700.HK, 9988 → 9988.HK, 1 → 0001.HK, 01797 → 1797.HK
    """
    c = code.strip()
    # Take last 4 digits for codes longer than 4 (AKShare uses 5-digit for HK)
    if len(c) > 4:
        c = c[-4:]
    padded = c.zfill(4)
    return f'{padded}.HK'


# ── Binance (crypto) ──────────────────────────────────────────────────
def fetch_crypto(symbols: list[str], start_date: str = '2024-01-01') -> dict:
    """Fetch daily OHLC from Binance public API."""
    def to_ms(d: str) -> int:
        return int(datetime.strptime(d, '%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp() * 1000)

    start_ms = to_ms(start_date)
    end_ms = int(time.time() * 1000)
    result = {}

    for sym in symbols:
        s = sym.upper().strip()
        if not any(s.endswith(suf) for suf in CRYPTO_SUFFIXES):
            s += 'USDT'
        url = (f'https://api.binance.com/api/v3/klines'
               f'?symbol={s}&interval=1d&startTime={start_ms}&endTime={end_ms}&limit=1000')
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        try:
            data = json.loads(urllib.request.urlopen(req, timeout=30).read())
        except Exception as e:
            print(f'  [warn] Binance {s}: {e}')
            continue
        candles = [{
            'date': time.strftime('%Y-%m-%d', time.gmtime(c[0] / 1000)),
            'open': float(c[1]), 'high': float(c[2]),
            'low': float(c[3]), 'close': float(c[4]),
            'volume': float(c[5]),
        } for c in data]
        result[s] = candles
        print(f'  Binance {s}: {len(candles)} candles -> {candles[-1]["date"]}')
        time.sleep(0.3)
    return result


# ── Yahoo Finance (stocks / futures / indices / forex / A-shares) ─────
def fetch_equity(symbols: list[str], start_date: str = '2024-01-01') -> dict:
    """Fetch daily OHLC from Yahoo Finance v8 chart API.

    A-share codes are auto-converted to .SS/.SZ suffixes.
    """
    result = {}
    start_ts = int(datetime.strptime(start_date, '%Y-%m-%d').timestamp())
    end_ts = int(time.time())

    for sym in symbols:
        s = sym.upper().strip()
        # A-share: convert 6-digit code to Yahoo format
        if s.isdigit() and len(s) == 6:
            s = a_share_to_yahoo(s)
        # HK stock: convert 1-5 digit code to Yahoo format
        elif s.isdigit() and 1 <= len(s) <= 5:
            s = hk_stock_to_yahoo(s)

        url = (f'https://query1.finance.yahoo.com/v8/finance/chart/{s}'
               f'?period1={start_ts}&period2={end_ts}&interval=1d')
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        try:
            raw = json.loads(urllib.request.urlopen(req, timeout=30).read())
            r = raw['chart']['result'][0]
            ts = r['timestamp']
            q = r['indicators']['quote'][0]
            candles = []
            for i, t in enumerate(ts):
                o, h, l, c, v = q['open'][i], q['high'][i], q['low'][i], q['close'][i], q.get('volume', [None]*len(ts))[i]
                if c is None:
                    continue
                candles.append({
                    'date': time.strftime('%Y-%m-%d', time.gmtime(t)),
                    'open': float(o) if o is not None else float(c),
                    'high': float(h) if h is not None else float(c),
                    'low': float(l) if l is not None else float(c),
                    'close': float(c),
                    'volume': float(v) if v is not None else 0.0,
                })
            result[s] = candles
            print(f'  Yahoo {s}: {len(candles)} candles -> {candles[-1]["date"]}')
        except Exception as e:
            print(f'  [warn] Yahoo {s}: {e}')
        time.sleep(0.3)
    return result


# ── AKShare (Chinese futures) ─────────────────────────────────────────
def fetch_cn_futures(symbols: list[str], start_date: str = '2024-01-01') -> dict:
    """Fetch daily OHLC for Chinese futures via AKShare (Sina source).

    Args:
        symbols: futures codes like ['IF','RB','AU','SC']
        start_date: 'YYYY-MM-DD'

    Returns:
        dict[symbol] -> list[dict] with date/open/high/low/close
    """
    try:
        import akshare as ak
    except ImportError:
        print('  [error] akshare not installed. Run: pip install akshare')
        return {}

    result = {}
    for sym in symbols:
        s = sym.upper().strip()
        akshare_sym = f'{s}0'  # AKShare uses CODE0 for main continuous contract
        try:
            df = ak.futures_zh_daily_sina(symbol=akshare_sym)
            if df is None or len(df) == 0:
                print(f'  [warn] AKShare {s}: no data')
                continue
            # Normalize column names (AKShare returns Chinese column names)
            col_map = {}
            for col in df.columns:
                cl = col.lower().strip()
                if '日期' in col or 'date' in cl:
                    col_map[col] = 'date'
                elif '开盘' in col or 'open' in cl:
                    col_map[col] = 'open'
                elif '最高' in col or 'high' in cl:
                    col_map[col] = 'high'
                elif '最低' in col or 'low' in cl:
                    col_map[col] = 'low'
                elif '收盘' in col or 'close' in cl:
                    col_map[col] = 'close'
            if len(col_map) < 4:
                # Try position-based approach
                cols = df.columns.tolist()
                if len(cols) >= 5:
                    col_map = {cols[0]: 'date', cols[1]: 'open', cols[2]: 'high',
                               cols[3]: 'low', cols[4]: 'close'}
            df = df.rename(columns=col_map)

            # Filter by start_date
            if 'date' in df.columns:
                df['date'] = df['date'].astype(str)
                df = df[df['date'] >= start_date]

            candles = []
            for _, row in df.iterrows():
                d = str(row.get('date', ''))
                if not d or d == 'nan':
                    continue
                try:
                    # Normalize date format
                    d = d.replace('/', '-').replace('.', '-')[:10]
                    o = float(row.get('open', 0) or 0)
                    h = float(row.get('high', 0) or 0)
                    l = float(row.get('low', 0) or 0)
                    c = float(row.get('close', 0) or 0)
                    if c == 0:
                        continue
                    candles.append({'date': d, 'open': o, 'high': h, 'low': l, 'close': c})
                except (ValueError, TypeError):
                    continue

            if candles:
                name = CN_FUTURES.get(s, s)
                store_key = f'CN_{s}'  # Store as CN_IF, CN_RB, etc. to avoid collision
                result[store_key] = candles
                print(f'  AKShare {s} ({name}): {len(candles)} candles -> {candles[-1]["date"]}')
            else:
                print(f'  [warn] AKShare {s}: no valid candles parsed')
        except Exception as e:
            print(f'  [warn] AKShare {s}: {type(e).__name__} - {e}')
        time.sleep(0.5)
    return result


# ── 同花顺概念板块 (AKShare) ──────────────────────────────────────────
def fetch_cn_concept(symbols: list[str], start_date: str = '2024-01-01') -> dict:
    """Fetch daily OHLCV for 同花顺 concept board indices via AKShare.

    Args:
        symbols: concept names like ['人工智能','半导体','军工','新能源车']
        start_date: 'YYYY-MM-DD'

    Returns:
        dict[concept_name] -> list[dict] with date/open/high/low/close/volume
    """
    try:
        import akshare as ak
    except ImportError:
        print('  [error] akshare not installed. Run: pip install akshare')
        return {}

    result = {}
    for name in symbols:
        try:
            df = ak.stock_board_concept_index_ths(symbol=name)
            if df is None or len(df) == 0:
                print(f'  [warn] Concept {name}: no data')
                continue

            # Normalize column names
            col_map = {}
            for col in df.columns:
                cs = str(col).strip()
                if '日期' in cs or 'date' in cs.lower():
                    col_map[col] = 'date'
                elif '开盘' in cs or 'open' in cs.lower():
                    col_map[col] = 'open'
                elif '最高' in cs or 'high' in cs.lower():
                    col_map[col] = 'high'
                elif '最低' in cs or 'low' in cs.lower():
                    col_map[col] = 'low'
                elif '收盘' in cs or 'close' in cs.lower():
                    col_map[col] = 'close'
                elif '成交' in cs and '量' in cs:
                    col_map[col] = 'volume'
                elif '成交' in cs and '额' in cs:
                    col_map[col] = 'turnover'
            df = df.rename(columns=col_map)

            # Filter by start_date
            if 'date' in df.columns:
                df['date'] = df['date'].astype(str)
                df = df[df['date'] >= start_date]

            candles = []
            for _, row in df.iterrows():
                d = str(row.get('date', ''))
                if not d or d == 'nan':
                    continue
                try:
                    d = d.replace('/', '-').replace('.', '-')[:10]
                    o = float(row.get('open', 0) or 0)
                    h = float(row.get('high', 0) or 0)
                    l = float(row.get('low', 0) or 0)
                    c = float(row.get('close', 0) or 0)
                    v = float(row.get('volume', 0) or 0)
                    if c == 0:
                        continue
                    candles.append({'date': d, 'open': o, 'high': h, 'low': l, 'close': c, 'volume': v})
                except (ValueError, TypeError):
                    continue

            if candles:
                result[name] = candles
                print(f'  Concept {name}: {len(candles)} candles -> {candles[-1]["date"]}')
            else:
                print(f'  [warn] Concept {name}: no valid candles parsed')
        except Exception as e:
            print(f'  [warn] Concept {name}: {type(e).__name__} - {e}')
        time.sleep(0.5)
    return result


# ── 申万行业指数 (AKShare) ──────────────────────────────────────────────
# SW industry name mapping (code → Chinese name)
SW_INDUSTRY_NAMES = {
    '801010': '农林牧渔', '801030': '基础化工', '801040': '钢铁', '801050': '有色金属',
    '801080': '电子', '801880': '汽车', '801110': '家用电器', '801120': '食品饮料',
    '801130': '纺织服饰', '801140': '轻工制造', '801150': '医药生物', '801160': '公用事业',
    '801170': '交通运输', '801180': '房地产', '801200': '商贸零售', '801210': '社会服务',
    '801780': '银行', '801790': '非银金融', '801230': '综合', '801710': '建筑材料',
    '801720': '建筑装饰', '801730': '电力设备', '801890': '机械设备', '801740': '国防军工',
    '801750': '计算机', '801760': '传媒', '801770': '通信', '801950': '煤炭',
    '801960': '石油石化', '801970': '环保', '801980': '美容护理',
}


def fetch_cn_sw_industry(symbols: list[str], start_date: str = '2024-01-01') -> dict:
    """Fetch daily OHLCV for 申万 (Shenwan) industry indices via AKShare.

    Args:
        symbols: SW industry codes like ['801080','801120'] or ['801080.SI']
        start_date: 'YYYY-MM-DD'

    Returns:
        dict[symbol] -> list[dict] with date/open/high/low/close/volume
    """
    try:
        import akshare as ak
    except ImportError:
        print('  [error] akshare not installed. Run: pip install akshare')
        return {}

    result = {}
    for sym in symbols:
        # Strip .SI suffix if present
        code = sym.upper().replace('.SI', '').strip()
        try:
            df = ak.index_hist_sw(symbol=code)
            if df is None or len(df) == 0:
                print(f'  [warn] SW {code}: no data')
                continue

            # Filter by start_date
            if '日期' in df.columns:
                df['日期'] = df['日期'].astype(str)
                df = df[df['日期'] >= start_date]

            candles = []
            for _, row in df.iterrows():
                d = str(row.get('日期', ''))
                if not d or d == 'nan':
                    continue
                try:
                    d = d.replace('/', '-').replace('.', '-')[:10]
                    o = float(row.get('开盘', 0) or 0)
                    h = float(row.get('最高', 0) or 0)
                    l = float(row.get('最低', 0) or 0)
                    c = float(row.get('收盘', 0) or 0)
                    v = float(row.get('成交量', 0) or 0)
                    if c == 0:
                        continue
                    candles.append({'date': d, 'open': o, 'high': h, 'low': l, 'close': c, 'volume': v})
                except (ValueError, TypeError):
                    continue

            if candles:
                name = SW_INDUSTRY_NAMES.get(code, code)
                store_key = f'SW_{code}'  # Store as SW_801080 to avoid collision
                result[store_key] = candles
                print(f'  SW {name} ({code}): {len(candles)} candles -> {candles[-1]["date"]}')
            else:
                print(f'  [warn] SW {code}: no valid candles parsed')
        except Exception as e:
            print(f'  [warn] SW {code}: {type(e).__name__} - {e}')
        time.sleep(0.3)
    return result


# ── Convenience: fetch by asset type ──────────────────────────────────
def fetch_ohlc(symbols: list[str], start_date: str = '2024-01-01') -> dict:
    """Route to correct fetcher based on symbol type.

    Returns merged dict suitable for writing to ohlc_daily.json.
    """
    crypto_syms = []
    a_share_syms = []
    cn_future_syms = []
    cn_concept_syms = []
    cn_sw_industry_syms = []
    equity_syms = []

    for s in symbols:
        t = detect_asset_type(s)
        if t == 'crypto':
            crypto_syms.append(s)
        elif t == 'a_share':
            a_share_syms.append(s)
        elif t == 'cn_future':
            cn_future_syms.append(s)
        elif t == 'cn_concept':
            cn_concept_syms.append(s)
        elif t == 'cn_sw_industry':
            cn_sw_industry_syms.append(s)
        else:
            equity_syms.append(s)

    out = {}
    if crypto_syms:
        out.update(fetch_crypto(crypto_syms, start_date))
    if a_share_syms:
        # Try Tencent first (no IP ban), fallback to Yahoo
        tencent_data = fetch_tencent_kline(a_share_syms, start_date)
        out.update(tencent_data)
        # Fallback: Yahoo for any symbols Tencent didn't get
        missing = [s for s in a_share_syms if a_share_to_yahoo(s) not in tencent_data]
        if missing:
            print(f'  [info] Tencent missed {len(missing)} symbols, trying Yahoo...')
            out.update(fetch_equity(missing, start_date))
    if equity_syms:
        out.update(fetch_equity(equity_syms, start_date))
    if cn_future_syms:
        out.update(fetch_cn_futures(cn_future_syms, start_date))
    if cn_concept_syms:
        out.update(fetch_cn_concept(cn_concept_syms, start_date))
    if cn_sw_industry_syms:
        out.update(fetch_cn_sw_industry(cn_sw_industry_syms, start_date))
    return out


# ── CLI test ──────────────────────────────────────────────────────────
if __name__ == '__main__':
    import sys
    syms = sys.argv[1:] or ['BTCUSDT', 'AAPL', '600519', 'IF']
    print(f'Fetching: {syms}')
    data = fetch_ohlc(syms)
    for sym, candles in data.items():
        print(f'{sym}: {len(candles)} candles, {candles[0]["date"]} -> {candles[-1]["date"]}')
