"""Wyckoff volume-price quant factors (10 caps).

Based on Richard D. Wyckoff's methodology as presented in:
  擒庄秘籍 — 威科夫量价交易技术实战教程 (孟洪涛译, 2019)

Core principles quantified:
  - Effort vs Result (努力 vs 结果): volume-price divergence
  - Buying/Selling Climax (抢购高潮/恐慌抛售): extreme volume + price reversal
  - Spring / Upthrust (弹簧/上冲回落): false breakouts with volume confirmation
  - Volume in Trend (趋势量): volume patterns during trends
  - Stopping Volume (阻止量): high volume that halts a move
  - Absorption / Distribution (吸筹/派发): volume structure in ranges
  - Secondary Test (二次测试): low-volume retest confirmation
"""
import numpy as np
import pandas as pd
from .registry import register, CapabilityOutput


# ─── Effort vs Result ───────────────────────────────────────────────────
# From Ch6/Ch13: "量价动作我们叫做努力没有结果"
# When volume (effort) is high but price result is minimal → reversal signal

@register('wyckoff_001_effort_no_result_bullish', 'structural_bias', 'long', 0.65, impl='rule')
def effort_no_result_bullish(f):
    """Bullish Effort-vs-Result: High volume stops a decline with minimal price progress.
    
    Down day with high volume but small body (effort without result = selling absorption).
    From Ch13: 恐慌抛售后巨量止跌 → 供应被吸收.
    """
    # Price is falling (negative 5d return) but today's body is small despite high volume
    declining = f['ret_5d'] < -0.03
    high_effort = f['vol_ratio_20'] > 2.0  # volume > 2x average
    small_result = f['body_pct'] < 0.4  # small candle body (indecision)
    # Price near 50-day low (potential support zone)
    near_low = f['close'] < f['low_50d'] * 1.05
    
    # Down day with high vol + small body = effort without bearish result
    down_day = f['close'] < f['open']
    trig = declining & high_effort & small_result & near_low & down_day
    
    score = np.where(trig, 0.7, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='long', confidence=0.65,
                            notes='Wyckoff Effort-vs-Result: selling effort without price progress near support')


@register('wyckoff_002_effort_no_result_bearish', 'structural_bias', 'short', 0.65, impl='rule')
def effort_no_result_bearish(f):
    """Bearish Effort-vs-Result: High volume fails to push price higher.
    
    Up day with high volume but small body (effort without result = distribution).
    From Ch13: 上涨顶部巨量不涨 → 需求耗尽.
    """
    rising = f['ret_5d'] > 0.03
    high_effort = f['vol_ratio_20'] > 2.0
    small_result = f['body_pct'] < 0.4
    near_high = f['close'] > f['high_50d'] * 0.95
    
    up_day = f['close'] > f['open']
    trig = rising & high_effort & small_result & near_high & up_day
    
    score = np.where(trig, -0.7, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='short', confidence=0.65,
                            notes='Wyckoff Effort-vs-Result: buying effort without price progress near resistance')


# ─── Buying Climax / Selling Climax ─────────────────────────────────────
# From Ch13: "突然增加的成交量表明一段行情结束，比如抢购高潮和恐慌抛售"

@register('wyckoff_003_selling_climax', 'structural_bias', 'long', 0.75, impl='rule')
def selling_climax(f):
    """Selling Climax (恐慌抛售): Extreme volume + sharp price drop + strong reversal close.
    
    From Ch13: "熊市的结束特征是低量小幅盘整（供应耗尽）"
    From Ch20: "震仓导致的恐慌抛售...然后市场进入低迷状态"
    """
    # Big volume spike (3x+ average)
    vol_spike = f['vol_ratio_20'] > 3.0
    # Sharp decline today
    big_drop = f['ret_1d'] < -0.05  # at least -5% daily
    # But close well off the low (reversal / hammer-like)
    lower_wick_long = f['lower_wick_pct'] > 0.5
    hl_range = f['high'] - f['low']
    close_off_low = ((f['close'] - f['low']) / hl_range.where(hl_range != 0, np.nan) > 0.4) if hasattr(hl_range, 'where') else ((f['close'] - f['low']) / (hl_range if hl_range != 0 else np.nan) > 0.4)
    
    # Price near long-term lows
    near_50d_low = f['close'] < f['low_50d'] * 1.05
    been_falling = f['ret_30d'] < -0.10
    
    trig = vol_spike & big_drop & (lower_wick_long | close_off_low) & near_50d_low & been_falling
    
    score = np.where(trig, 0.8, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='long', confidence=0.75,
                            notes='Wyckoff Selling Climax: panic volume + reversal close near lows')


@register('wyckoff_004_buying_climax', 'structural_bias', 'short', 0.75, impl='rule')
def buying_climax(f):
    """Buying Climax (抢购高潮): Extreme volume + sharp price rise + failure to hold highs.
    
    From Ch13: "牛市结束的特征是剧烈波动伴随巨量（抢购高潮），但是不涨"
    """
    vol_spike = f['vol_ratio_20'] > 3.0
    big_rise = f['ret_1d'] > 0.05
    upper_wick_long = f['upper_wick_pct'] > 0.5
    hl_range2 = f['high'] - f['low']
    close_off_high = ((f['high'] - f['close']) / hl_range2.where(hl_range2 != 0, np.nan) > 0.3) if hasattr(hl_range2, 'where') else ((f['high'] - f['close']) / (hl_range2 if hl_range2 != 0 else np.nan) > 0.3)
    
    near_50d_high = f['close'] > f['high_50d'] * 0.95
    been_rising = f['ret_30d'] > 0.10
    
    trig = vol_spike & big_rise & (upper_wick_long | close_off_high) & near_50d_high & been_rising
    
    score = np.where(trig, -0.8, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='short', confidence=0.75,
                            notes='Wyckoff Buying Climax: extreme volume + failure at highs')


# ─── Spring with Volume Confirmation ────────────────────────────────────
# Enhancement of existing cap_024: adds volume requirement

@register('wyckoff_005_spring_with_volume', 'structural_bias', 'long', 0.75, impl='rule')
def spring_with_volume(f):
    """Spring (弹簧) with volume confirmation — stronger than cap_024.
    
    From Ch20: 震仓行为 — 迅速下跌冲破支撑，制造恐慌，逼迫公众抛售.
    Volume must be elevated (>1.5x average) for the spring to be valid.
    Low volume spring = likely a trap for bulls (not enough commitment).
    """
    near_low = f['close'] < f['low_50d'] * 1.03
    wick_below = f['low'] < f['low_50d'].shift(1)  # pierced prior low
    close_above = f['close'] > f['low_50d'].shift(1)  # closed back above
    long_lower_wick = f['lower_wick_pct'] > 0.4
    
    # Volume confirmation: spring needs elevated volume to be valid
    vol_confirmed = f['vol_ratio_20'] > 1.5  # at least 1.5x average
    
    trig = near_low & wick_below & close_above & long_lower_wick & vol_confirmed
    
    score = np.where(trig, 0.8, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='long', confidence=0.75,
                            notes='Wyckoff Spring + Volume: false breakdown with volume confirmation')


# ─── Upthrust with Volume Confirmation ──────────────────────────────────
# Enhancement of existing cap_025

@register('wyckoff_006_upthrust_with_volume', 'structural_bias', 'short', 0.75, impl='rule')
def upthrust_with_volume(f):
    """Upthrust (上冲回落/UT) with volume confirmation — stronger than cap_025.
    
    From Ch20: "价格冲到顶部之后都维持不住，这属于上冲回落，是股票走弱的信号"
    Volume should be elevated (>1.2x), but the key is the failure to hold.
    High-volume upthrust = distribution; low volume = just a test.
    """
    near_high = f['close'] > f['high_50d'] * 0.97
    wick_above = f['high'] > f['high_50d'].shift(1)
    close_below = f['close'] < f['high_50d'].shift(1)
    long_upper_wick = f['upper_wick_pct'] > 0.35
    
    vol_confirmed = f['vol_ratio_20'] > 1.2
    
    trig = near_high & wick_above & close_below & long_upper_wick & vol_confirmed
    
    score = np.where(trig, -0.8, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='short', confidence=0.75,
                            notes='Wyckoff Upthrust + Volume: false breakout with volume confirmation')


# ─── Healthy Pullback / Unhealthy Rally (趋势中的量价确认) ──────────────
# From Ch19 Buy Test #2: 反弹量增+回调量缩 = 看涨
# From Ch19 Sell Test #2: 反弹量缩+回调量增 = 看跌

@register('wyckoff_007_healthy_pullback', 'structural_bias', 'long', 0.6, impl='rule')
def healthy_pullback(f):
    """Healthy pullback in uptrend: price pulls back on declining volume.
    
    From Ch19 Buy Test #2: "交易活动看涨：反弹时量递增，回调时量递减"
    From Ch13: "回调的成交量递减，直到耗尽...价格继续上涨的信号"
    """
    # In an uptrend (price above moving averages)
    uptrend = (f['close'] > f['ma50']) & f['uptrend_20d']
    # Currently pulling back (short-term decline)
    pulling_back = (f['close'] < f['close'].shift(3)) & (f['ret_5d'] < 0)
    # Volume declining (5d vol < 20d vol)
    vol_declining = f['vol_trend_contracting'].astype(bool)
    # Volume today is low
    vol_low = f['vol_ratio_20'] < 0.7
    
    trig = uptrend & pulling_back & (vol_declining | vol_low)
    
    score = np.where(trig, 0.6, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='long', confidence=0.6,
                            notes='Wyckoff Healthy Pullback: uptrend pullback on declining volume = supply drying up')


@register('wyckoff_008_unhealthy_rally', 'structural_bias', 'short', 0.6, impl='rule')
def unhealthy_rally(f):
    """Unhealthy rally in downtrend: price bounces on declining volume.
    
    From Ch19 Sell Test #2: "交易活动看跌：反弹时量递减，回调时量递增"
    From Ch13: "上涨趋势或者反弹顶部出现低量...是看跌信号，低量表示需求耗尽"
    """
    downtrend = (f['close'] < f['ma50']) & f['downtrend_20d']
    bouncing = (f['close'] > f['close'].shift(3)) & (f['ret_5d'] > 0)
    vol_declining = f['vol_trend_contracting'].astype(bool)
    vol_low = f['vol_ratio_20'] < 0.7
    
    trig = downtrend & bouncing & (vol_declining | vol_low)
    
    score = np.where(trig, -0.6, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='short', confidence=0.6,
                            notes='Wyckoff Unhealthy Rally: downtrend bounce on declining volume = demand absent')


# ─── Stopping Volume ────────────────────────────────────────────────────
# From Ch13/Ch20: 放量止跌 — high volume that stops a decline

@register('wyckoff_009_stopping_volume', 'structural_bias', 'long', 0.7, impl='rule')
def stopping_volume(f):
    """Stopping Volume (阻止量): High volume appears and price stops declining.
    
    From Ch13: "如果某一股票通常每天的成交量是2000股左右...但是某一天价格携带
    3000到4000股的成交量向下跌破支撑，这是从低迷到活跃的转变"
    
    Here we detect: after a decline, volume surges and price stabilizes (stops going down).
    This is absorption — smart money accumulating.
    """
    been_falling = f['ret_14d'] < -0.05  # declining recently
    vol_surge = f['vol_ratio_20'] > 2.5   # volume spike
    # Price stopped falling: today's close is near or above yesterday's
    stopped = f['close'] >= f['close'].shift(1) * 0.98  # not dropping further
    # Or: closing above the open (absorption day)
    green_day = f['is_green'].astype(bool)
    
    trig = been_falling & vol_surge & (stopped | green_day)
    
    score = np.where(trig, 0.7, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='long', confidence=0.7,
                            notes='Wyckoff Stopping Volume: surge volume halts decline = absorption')


# ─── Secondary Test ─────────────────────────────────────────────────────
# From Ch20: Spring后低量回踩确认 — low volume retest = valid

@register('wyckoff_010_secondary_test', 'structural_bias', 'long', 0.7, impl='rule')
def secondary_test(f):
    """Secondary Test (二次测试): After a spring/shakeout, price retests the low on LOW volume.
    
    From Ch20: "接下来支撑持续抬高和低量回调，说明需求大于供应"
    A successful secondary test confirms the spring was genuine, not a trap.
    """
    # Recent spring-like behavior: price was near 50d low 5-10 days ago, now has recovered somewhat
    was_near_low = f['close'].shift(5) < f['low_50d'].shift(5) * 1.03
    recovered = f['close'] > f['close'].shift(5) * 1.02  # modest recovery
    
    # Now pulling back but on very low volume
    pulling_back = f['close'] < f['close'].shift(2)
    vol_very_low = f['vol_ratio_20'] < 0.5  # volume < 50% of average
    
    # Support holding: pullback stays above prior low
    above_prior_low = f['close'] > f['low_50d'].shift(5)
    
    trig = was_near_low & recovered & pulling_back & vol_very_low & above_prior_low
    
    score = np.where(trig, 0.7, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='long', confidence=0.7,
                            notes='Wyckoff Secondary Test: low-volume retest after spring = confirmation')


# ─── Volume-Based Accumulation / Distribution Detection ─────────────────
# From Ch13: 吸筹 = 低位横盘 + 阳线放量/阴线缩量

@register('wyckoff_011_accumulation_volume', 'structural_bias', 'long', 0.65, impl='rule')
def accumulation_volume_structure(f):
    """Accumulation volume structure: at range lows, up-days have higher volume than down-days.
    
    From Ch13: "主力资金为了吸筹，会制造这种低迷的市场...他们被动地吸收市场上的卖单"
    Key signature: in a low price zone, green candles average higher volume than red candles.
    """
    # Price in lower half of 50-day range (potential accumulation zone)
    range_position = (f['close'] - f['low_50d']) / (f['high_50d'] - f['low_50d']).replace(0, np.nan)
    in_lower_range = range_position < 0.35
    
    # Compare recent up-day vs down-day volume (5-day rolling)
    is_green = f['is_green'].astype(bool)
    vol_series = f['volume'].copy()
    
    # Rolling 10-day: avg volume on up days vs down days
    up_vol = vol_series.where(is_green, 0).rolling(10, min_periods=5).sum()
    dn_vol = vol_series.where(~is_green, 0).rolling(10, min_periods=5).sum()
    up_count = is_green.astype(int).rolling(10, min_periods=5).sum()
    dn_count = (~is_green).astype(int).rolling(10, min_periods=5).sum()
    
    avg_up_vol = up_vol / up_count.replace(0, np.nan)
    avg_dn_vol = dn_vol / dn_count.replace(0, np.nan)
    
    # Accumulation signature: up days have >30% more volume than down days
    accumulation = (avg_up_vol > avg_dn_vol * 1.3) & (up_count >= 3) & (dn_count >= 3)
    
    trig = in_lower_range & accumulation
    
    score = np.where(trig, 0.65, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='long', confidence=0.65,
                            notes='Wyckoff Accumulation: up-day volume > down-day volume in lower price range')


@register('wyckoff_012_distribution_volume', 'structural_bias', 'short', 0.65, impl='rule')
def distribution_volume_structure(f):
    """Distribution volume structure: at range highs, down-days have higher volume than up-days.
    
    From Ch13: "牛市结束的特征是剧烈波动伴随巨量（抢购高潮），但是不涨"
    Key signature: in a high price zone, red candles average higher volume than green candles.
    """
    range_position = (f['close'] - f['low_50d']) / (f['high_50d'] - f['low_50d']).replace(0, np.nan)
    in_upper_range = range_position > 0.65
    
    is_green = f['is_green'].astype(bool)
    vol_series = f['volume'].copy()
    
    up_vol = vol_series.where(is_green, 0).rolling(10, min_periods=5).sum()
    dn_vol = vol_series.where(~is_green, 0).rolling(10, min_periods=5).sum()
    up_count = is_green.astype(int).rolling(10, min_periods=5).sum()
    dn_count = (~is_green).astype(int).rolling(10, min_periods=5).sum()
    
    avg_up_vol = up_vol / up_count.replace(0, np.nan)
    avg_dn_vol = dn_vol / dn_count.replace(0, np.nan)
    
    # Distribution signature: down days have >30% more volume than up days
    distribution = (avg_dn_vol > avg_up_vol * 1.3) & (up_count >= 3) & (dn_count >= 3)
    
    trig = in_upper_range & distribution
    
    score = np.where(trig, -0.65, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='short', confidence=0.65,
                            notes='Wyckoff Distribution: down-day volume > up-day volume in upper price range')


# ─── Volume Progression (量的节奏) ──────────────────────────────────────
# From Ch13: "成交量的增减更重要。循序渐进的变化和突然的变化..."

@register('wyckoff_013_volume_expansion', 'structural_bias', 'long', 0.55, impl='rule')
def volume_expansion(f):
    """Volume expansion with price confirmation: rising volume + rising price.
    
    From Ch13: "上升趋势中，成交量以一个持续稳定的节奏增加，说明价格会持续上涨"
    Gas pedal analogy: sustained volume increase = sustained trend momentum.
    """
    # Price rising
    price_rising = f['ret_5d'] > 0.02
    # Volume expanding (5d vol SMA > 20d vol SMA)
    vol_expanding = f['vol_trend_5v20'].astype(bool)
    # Not yet at climax
    not_climax = f['vol_ratio_20'] < 3.0
    # Price above 50MA (uptrend context)
    above_ma = f['close'] > f['ma50']
    
    trig = price_rising & vol_expanding & not_climax & above_ma
    
    score = np.where(trig, 0.55, 0.0)
    return CapabilityOutput(triggered=trig, score=score, bias='long', confidence=0.55,
                            notes='Wyckoff Volume Expansion: rising volume supporting uptrend momentum')
