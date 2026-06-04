#!/usr/bin/env python3
"""
EM Fetcher — 东方财富 API 直接 HTTP 封装（带限速/重试/UA轮换）

用法:
    from em_fetcher import EM
    em = EM()
    boards = em.get_all_concept_boards()       # 全部概念板块
    stocks = em.get_board_stocks('BK1169')     # 板块成分股
    quote  = em.get_stock_spot('600519')       # 单只实时行情
    quotes = em.get_batch_spot(['600519','000858'])  # 批量行情
"""
import urllib.request, json, time, random, logging
from typing import Optional

logger = logging.getLogger('em_fetcher')

USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/605.1.15',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36',
]

EM_API = 'https://push2.eastmoney.com/api/qt/clist/get'
EM_HEADERS = {
    'Referer': 'https://quote.eastmoney.com/',
}


class EM:
    """东方财富 HTTP API 封装"""
    
    def __init__(self, min_sleep: float = 2.5, max_sleep: float = 4.5, max_retry: int = 2):
        self.min_sleep = min_sleep
        self.max_sleep = max_sleep
        self.max_retry = max_retry
        self._last_req = 0.0
    
    def _rate_limit(self):
        """速率限制：确保请求间隔足够"""
        now = time.time()
        elapsed = now - self._last_req
        if elapsed < self.min_sleep:
            time.sleep(self.min_sleep - elapsed)
        # Jitter
        time.sleep(random.uniform(0, self.max_sleep - self.min_sleep))
        self._last_req = time.time()
    
    def _get(self, params: dict) -> Optional[dict]:
        """带限速+重试的 GET 请求"""
        ua = random.choice(USER_AGENTS)
        headers = {**EM_HEADERS, 'User-Agent': ua}
        qs = '&'.join(f'{k}={v}' for k, v in params.items())
        url = f'{EM_API}?{qs}'
        
        for attempt in range(self.max_retry + 1):
            self._rate_limit()
            try:
                req = urllib.request.Request(url, headers=headers)
                raw = urllib.request.urlopen(req, timeout=10).read()
                return json.loads(raw)
            except Exception as e:
                if attempt < self.max_retry:
                    wait = 2 ** attempt * 3
                    logger.debug(f'EM retry {attempt+1} after {wait}s: {e}')
                    time.sleep(wait)
                else:
                    logger.warning(f'EM failed after {self.max_retry+1} attempts: {e}')
                    return None
    
    # ── 概念板块 ──
    
    def get_all_concept_boards(self) -> dict[str, str]:
        """获取全部同花顺概念板块。返回 {code: name}"""
        boards = {}
        for page in range(1, 6):
            data = self._get({
                'pn': str(page), 'pz': '100', 'po': '0', 'np': '1',
                'fltt': '2', 'invt': '2', 'fid': 'f3',
                'fs': 'm:90+t:3', 'fields': 'f12,f14',
            })
            if not data:
                break
            items = data.get('data', {}).get('diff', [])
            if not items:
                break
            for item in items:
                boards[item.get('f12', '')] = item.get('f14', '')
        return boards
    
    def get_all_industry_boards(self) -> dict[str, str]:
        """获取全部申万行业板块。返回 {code: name}"""
        boards = {}
        for page in range(1, 6):
            data = self._get({
                'pn': str(page), 'pz': '100', 'po': '0', 'np': '1',
                'fltt': '2', 'invt': '2', 'fid': 'f3',
                'fs': 'm:90+t:2', 'fields': 'f12,f14',
            })
            if not data:
                break
            items = data.get('data', {}).get('diff', [])
            if not items:
                break
            for item in items:
                boards[item.get('f12', '')] = item.get('f14', '')
        return boards
    
    def search_boards(self, keyword: str) -> list[dict]:
        """在所有概念板块中搜索关键词。返回 [{code, name}]"""
        boards = self.get_all_concept_boards()
        return [{'code': c, 'name': n} for c, n in boards.items() if keyword in n]
    
    def get_board_stocks(self, board_code: str, top_n: int = 100) -> list[dict]:
        """获取板块成分股。
        
        board_code: BKxxxx 格式
        返回 [{code, name, price, change_pct, pe, total_mv, turnover}]
        """
        data = self._get({
            'pn': '1', 'pz': str(top_n), 'po': '0', 'np': '1',
            'fltt': '2', 'invt': '2', 'fid': 'f3',
            'fs': f'b:{board_code}+f:!50',  # 排除ST
            'fields': 'f12,f14,f2,f3,f4,f15,f20,f21',
        })
        if not data:
            return []
        items = data.get('data', {}).get('diff', [])
        results = []
        for s in items:
            results.append({
                'code': str(s.get('f12', '')),
                'name': str(s.get('f14', '')),
                'price': float(s.get('f2', 0) or 0),
                'change_pct': float(s.get('f3', 0) or 0),
                'turnover': float(s.get('f4', 0) or 0),
                'pe_ttm': float(s.get('f15', 0) or 0),
                'total_mv': float(s.get('f20', 0) or 0),
            })
        return results
    
    # ── 股票行情 ──
    
    def get_batch_spot(self, codes: list[str]) -> dict:
        """批量获取实时行情。返回 {code: {name, price, change_pct, pe, total_mv, turnover}}"""
        if not codes:
            return {}
        data = self._get({
            'pn': '1', 'pz': str(len(codes)), 'po': '0', 'np': '1',
            'fltt': '2', 'invt': '2', 'fid': 'f3',
            'fs': ','.join(codes),
            'fields': 'f12,f14,f2,f3,f4,f15,f20,f21',
        })
        if not data:
            return {}
        items = data.get('data', {}).get('diff', [])
        result = {}
        for s in items:
            code = str(s.get('f12', ''))
            result[code] = {
                'name': str(s.get('f14', '')),
                'price': float(s.get('f2', 0) or 0),
                'change_pct': float(s.get('f3', 0) or 0),
                'turnover': float(s.get('f4', 0) or 0),
                'pe_ttm': float(s.get('f15', 0) or 0),
                'total_mv': float(s.get('f20', 0) or 0),
            }
        return result


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    em = EM()
    
    print('=== 搜索概念板块: 光模块 ===')
    boards = em.search_boards('光模块')
    if not boards:
        print('未找到"光模块"，搜索CPO...')
        boards = em.search_boards('CPO')
    for b in boards:
        print(f'  {b["code"]}: {b["name"]}')
        stocks = em.get_board_stocks(b['code'], 5)
        for s in stocks:
            mv = f"{s['total_mv']/1e8:.1f}亿" if s['total_mv'] else '-'
            print(f'    {s["code"]} {s["name"]:10s} {s["change_pct"]:+.2f}% PE:{s["pe_ttm"]:.0f} {mv}')
