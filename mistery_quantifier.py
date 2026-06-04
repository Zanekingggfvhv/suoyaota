#!/usr/bin/env python3
"""
Mistery Quantifier — Mimiwftt 交易规则的 Python 量化实现

三级共振判断 + 均线系统 + 仓位管理 + 买卖信号

用法:
    from mistery_quantifier import MisteryQuantifier
    mq = MisteryQuantifier()
    result = mq.analyze(ohlcv_df, market_bias=0.2, sector_heat=0.8)
    # result: {signal, ma_status, resonance, position_suggest, risk_level}
"""
import numpy as np
from typing import Optional

class MisteryQuantifier:
    """Mimiwftt 趋势交易法量化引擎"""
    
    def __init__(self):
        self.MA_PERIODS = [5, 10, 20, 60, 120]
    
    # ── 均线系统 ──
    
    def compute_mas(self, close: np.ndarray) -> dict:
        """计算多周期均线，返回 {ma5, ma10, ma20, ma60, ma120}"""
        mas = {}
        for p in self.MA_PERIODS:
            if len(close) >= p:
                mas[f'ma{p}'] = np.mean(close[-p:])
            else:
                mas[f'ma{p}'] = None
        return mas
    
    def evaluate_ma_position(self, price: float, mas: dict) -> dict:
        """评估价格相对于均线的位置。
        
        核心规则:
            - 不上20日线 → 不买
            - 不破5日线 → 不卖  
            - 破5日线 → 减半仓
            - 破10日线 → 清仓离场
            - 躺60日线以下 → 不要买
        """
        status = {}
        
        for p in [5, 10, 20, 60]:
            ma = mas.get(f'ma{p}')
            if ma is None or ma == 0:
                status[f'above_ma{p}'] = None
                continue
            status[f'above_ma{p}'] = price > ma
            status[f'dist_ma{p}_pct'] = (price - ma) / ma * 100
        
        # 均线排列 (多头/空头)
        ma5 = mas.get('ma5')
        ma10 = mas.get('ma10')
        ma20 = mas.get('ma20')
        
        if all(v is not None for v in [ma5, ma10, ma20]):
            if ma5 > ma10 > ma20:
                status['alignment'] = 'bullish'  # 多头排列
            elif ma5 < ma10 < ma20:
                status['alignment'] = 'bearish'  # 空头排列
            else:
                status['alignment'] = 'mixed'
        else:
            status['alignment'] = 'unknown'
        
        # 核心规则引擎
        rules = {}
        rules['can_buy'] = price > ma20 if (mas.get('ma20') and mas['ma20'] > 0) else False
        rules['can_hold'] = price > ma5 if (mas.get('ma5') and mas['ma5'] > 0) else False
        rules['reduce_half'] = price < ma5 if (mas.get('ma5') and mas['ma5'] > 0) else False
        rules['sell_all'] = price < ma10 if (mas.get('ma10') and mas['ma10'] > 0) else False
        rules['dont_touch'] = price < ma60 if (mas.get('ma60') and mas['ma60'] > 0) else False
        
        status['rules'] = rules
        return status
    
    # ── 三级共振 ──
    
    def check_resonance(self, market_bias: float, sector_heat: float, stock_signal: float) -> dict:
        """三级共振检查。
        
        Args:
            market_bias: 大盘bias (-1 ~ +1), 来自锁妖塔consensus
            sector_heat: 板块热度 (-1 ~ +1), 来自sector_heat
            stock_signal: 个股信号 (-1 ~ +1), 来自均线系统 + factor consensus
        
        Returns:
            {resonance, market_dir, sector_dir, stock_dir, score}
        """
        def direction(v):
            if v > 0.15: return 'bullish'
            if v < -0.15: return 'bearish'
            return 'neutral'
        
        market_dir = direction(market_bias)
        sector_dir = direction(sector_heat)
        stock_dir = direction(stock_signal)
        
        # 共振判定
        directions = [market_dir, sector_dir, stock_dir]
        bullish_count = directions.count('bullish')
        bearish_count = directions.count('bearish')
        
        if bullish_count == 3:
            resonance = '三多共振'
            score = 1.0
        elif bearish_count == 3:
            resonance = '三空共振'
            score = -1.0
        elif bullish_count >= 2 and bearish_count == 0:
            resonance = '偏多'
            score = 0.5
        elif bearish_count >= 2 and bullish_count == 0:
            resonance = '偏空'
            score = -0.5
        else:
            resonance = '分歧'
            score = 0.0
        
        return {
            'resonance': resonance,
            'score': score,
            'market': market_dir,
            'sector': sector_dir,
            'stock': stock_dir,
        }
    
    # ── 仓位管理 ──
    
    def suggest_position(self, resonance_score: float, ma_bullish: bool, dont_touch: bool) -> dict:
        """建议仓位。
        
        牛市上升期: 7-8成
        牛市调整: 3-4成
        熊市: 2-3成
        大级别底部: 逐渐加满
        """
        if dont_touch:
            return {'ratio': 0.0, 'level': '空仓', 'reason': '60日线下方，不碰'}
        
        if resonance_score >= 1.0 and ma_bullish:
            base = 0.75
        elif resonance_score >= 0.5:
            base = 0.50
        elif resonance_score <= -0.5:
            base = 0.15
        elif resonance_score <= -1.0:
            base = 0.0
        else:
            base = 0.30  # 分歧
        
        # 根据均线微调
        if not ma_bullish:
            base *= 0.5
        
        ratio = round(max(0, min(1, base)), 2)
        
        if ratio >= 0.7:
            level = '重仓'
        elif ratio >= 0.4:
            level = '中等'
        elif ratio >= 0.1:
            level = '轻仓'
        else:
            level = '空仓'
        
        return {'ratio': ratio, 'level': level}
    
    # ── 综合信号 ──
    
    def analyze(self, ohlcv, market_bias=0.0, sector_heat=0.0):
        """完整分析流水线。
        
        Args:
            ohlcv: DataFrame with ['close'] column, or price list
            market_bias: 锁妖塔 consensus bias (-1 ~ +1)
            sector_heat: 板块热度 (-1 ~ +1)
        """
        close = np.array(ohlcv['close'].values if hasattr(ohlcv, 'values') else ohlcv)
        price = close[-1] if len(close) > 0 else 0
        
        # 1. 均线分析
        mas = self.compute_mas(close)
        ma_status = self.evaluate_ma_position(price, mas)
        
        # 2. 个股信号 (来自均线系统)
        rules = ma_status.get('rules', {})
        stock_signal = 0.0
        if rules.get('can_buy', False) and ma_status.get('alignment') == 'bullish':
            stock_signal = 0.5
        if rules.get('sell_all', False):
            stock_signal = -0.5
        if rules.get('dont_touch', False):
            stock_signal = -0.8
        
        # 3. 三级共振
        resonance = self.check_resonance(market_bias, sector_heat, stock_signal)
        
        # 4. 仓位
        position = self.suggest_position(
            resonance['score'],
            ma_status.get('alignment') == 'bullish',
            rules.get('dont_touch', False),
        )
        
        # 5. 综合信号
        total_score = (resonance['score'] * 0.5 + 
                       (0.3 if stock_signal > 0 else -0.3 if stock_signal < 0 else 0) +
                       position['ratio'] * 0.2)
        
        if total_score > 0.5:
            signal = '🟢 买入'
        elif total_score > 0.1:
            signal = '🟡 观望'
        elif total_score > -0.3:
            signal = '⚪ 中性'
        elif total_score > -0.6:
            signal = '🟠 警惕'
        else:
            signal = '🔴 卖出'
        
        return {
            'signal': signal,
            'score': round(total_score, 2),
            'price': price,
            'mas': {k: round(v, 2) if v else None for k, v in mas.items()},
            'ma_status': {
                'above_ma5': ma_status.get('above_ma5'),
                'above_ma20': ma_status.get('above_ma20'),
                'above_ma60': ma_status.get('above_ma60'),
                'alignment': ma_status.get('alignment'),
                'rules': rules,
            },
            'resonance': resonance,
            'position': position,
        }


# ── CLI 快速测试 ──
if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == '--demo':
        import random
        mq = MisteryQuantifier()
        # 模拟30日价格数据
        prices = [100 + i * 0.5 + random.uniform(-2, 2) for i in range(30)]
        result = mq.analyze(prices, market_bias=0.3, sector_heat=0.6)
        
        print(f"信号: {result['signal']}  (得分: {result['score']})")
        print(f"现价: {result['price']:.2f}")
        print(f"均线排列: {result['ma_status']['alignment']}")
        print(f"MA5上: {result['ma_status']['above_ma5']}  MA20上: {result['ma_status']['above_ma20']}  MA60上: {result['ma_status']['above_ma60']}")
        print(f"三级共振: {result['resonance']['resonance']}")
        print(f"建议仓位: {result['position']['level']} ({result['position']['ratio']*100:.0f}%)")
