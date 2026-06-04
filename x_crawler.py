#!/usr/bin/env python3
"""
X Crawler — 统一 X/Twitter 推文爬虫 + 摘要提取

使用 X GraphQL API 认证模式（auth_token + ct0），
统一现有的 scrape_tweets*.py + x_crawler/crawl.py + extract.py。

用法:
    # 设置环境变量（推荐，避免token泄露）
    set X_AUTH_TOKEN=ec099b5c40bcacb7247b2a0d0b38b717cfbd6e5e
    set X_CT0=22db0843e559773f7f47b18d3a7d887ee2c76117af8d3333fe551dbebeea113427c4090ee2247d4484ba1b493d814cebb14c5f86015ebe5580a5f56c32ee1707f82c1d789b226d9cdc417fde4fa4fc05
    python x_crawler.py --handle Mimiwftt --count 50

    # 或直接传参
    python x_crawler.py --handle Mimiwftt --auth-token <TOKEN> --ct0 <CT0>

    # 提取摘要
    python x_crawler.py --handle Mimiwftt --extract

    # 增量更新（只抓最新的）
    python x_crawler.py --handle Mimiwftt --update

输出:
    crypto-kol-quant/x_crawler/abstracts/YYYY-MM/{handle}.json
"""
import sys, os, json, time, re, argparse, warnings
from datetime import datetime, timezone
from typing import Optional
from pathlib import Path

warnings.filterwarnings("ignore")

# ── 路径 ───────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ABSTRACTS_DIR = os.path.join(BASE_DIR, "crypto-kol-quant", "x_crawler", "abstracts")
KB_INDEX = os.path.join(BASE_DIR, "crypto-kol-quant", "x_crawler", "kb_index.json")

# X API 常量
# GraphQL API — 支持 auth_token + ct0 认证
X_GQL = "https://x.com/i/api/graphql"
# 端点 ID（会变，从页面 source 抓或从已知 id 试）
X_USER_BY_SCREEN = "NimuplG1OB7Fd2btCLdBOw/UserByScreenName"
X_USER_TWEETS = "QWF3SzpHmykQHsQMixG0cg/UserTweets"
X_GUEST_TOKEN = "https://api.x.com/1.1/guest/activate.json"

# GraphQL features 参数（从页面抓取）
GQL_FEATURES = {
    "hidden_profile_likes_enabled": True,
    "hidden_profile_subscriptions_enabled": True,
    "responsive_web_graphql_exclude_directive_enabled": True,
    "verified_phone_label_enabled": False,
    "highlights_tweets_tab_ui_enabled": True,
    "responsive_web_twitter_article_tweet_consumption_enabled": True,
    "responsive_web_graphql_skip_user_profile_image_extensions_enabled": False,
    "responsive_web_graphql_timeline_navigation_enabled": True,
    "responsive_web_graphql_timeline_navigation_enabled": True,
    "tweetypie_unmention_optimization_enabled": True,
    "vibe_api_enabled": True,
    "responsive_web_edit_tweet_api_enabled": True,
    "graphql_is_translatable_rweb_tweet_is_translatable_enabled": True,
    "view_counts_everywhere_api_enabled": True,
    "longform_notetweets_consumption_enabled": True,
    "longform_notetweets_rich_text_read_enabled": True,
    "longform_notetweets_inline_media_enabled": True,
    "responsive_web_media_download_video_enabled": False,
    "rweb_video_timestamps_enabled": True,
}


class XCrawler:
    """统一 X 爬虫"""
    
    def __init__(self, auth_token: str = "", ct0: str = ""):
        self.auth_token = auth_token or os.environ.get('X_AUTH_TOKEN', '')
        self.ct0 = ct0 or os.environ.get('X_CT0', '')
        self._guest_token = None
        self._session = None
    
    @property
    def session(self):
        """带认证的 requests session"""
        if self._session is None:
            import requests as req
            self._session = req.Session()
            self._session.headers.update({
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
                'Origin': 'https://x.com',
                'Referer': 'https://x.com/',
            })
            
            if self.auth_token and self.ct0:
                # 认证模式：最可靠
                self._session.cookies.set('auth_token', self.auth_token, domain='.x.com')
                self._session.cookies.set('ct0', self.ct0, domain='.x.com')
                self._session.headers['X-Csrf-Token'] = self.ct0
                self._session.headers['Authorization'] = 'Bearer AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA'
                self._mode = 'authenticated'
            else:
                # 访客模式：降级
                self._session.headers['Authorization'] = 'Bearer AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA'
                self._mode = 'guest'
        return self._session
    
    def _api_get(self, url_template: str, params: dict = None) -> Optional[dict]:
        """带重试和多域名回退的 API 请求"""
        domains = ['https://x.com/i/api/graphql/', 'https://api.x.com/i/api/graphql/', 'https://twitter.com/i/api/graphql/']
        
        for domain in domains:
            url = f'{domain}{url_template}'
            for attempt in range(2):
                try:
                    r = self.session.get(url, params=params, timeout=15)
                    if r.status_code == 200:
                        return r.json()
                    if r.status_code in (401, 403):
                        print(f"  ❌ 认证失败 ({r.status_code})")
                        break  # 跳出内循环，试下一个域名
                    if r.status_code == 429:
                        wait = 30 * (attempt + 1)
                        print(f"  ⏳ 限流，等待 {wait}s...")
                        time.sleep(wait)
                        continue
                    print(f"  ⚠️  HTTP {r.status_code}, 重试 {attempt+1}...")
                    time.sleep(3)
                except Exception as e:
                    if attempt < 1:
                        print(f"  ⚠️  请求异常: {e}")
                        time.sleep(5)
                        continue
        return None
    
    def _ensure_guest_token(self):
        """获取/刷新访客 token"""
        if self._guest_token:
            return self._guest_token
        try:
            r = self.session.post(X_GUEST_TOKEN, timeout=10)
            if r.status_code == 200:
                self._guest_token = r.json().get('guest_token')
                self.session.headers['X-Guest-Token'] = self._guest_token
                return self._guest_token
        except:
            pass
        return None
    
    def _gql_get(self, endpoint: str, variables: dict) -> Optional[dict]:
        """GraphQL GET 请求"""
        params = {
            'variables': json.dumps(variables),
            'features': json.dumps(GQL_FEATURES),
        }
        for attempt in range(3):
            try:
                r = self.session.get(f'{X_GQL}/{endpoint}', params=params, timeout=15)
                if r.status_code == 200:
                    return r.json()
                if r.status_code in (401, 403, 404):
                    return None
                if r.status_code == 429:
                    wait = 30 * (attempt + 1)
                    print(f"  ⏳ 限流，等待 {wait}s...")
                    time.sleep(wait)
                    continue
                time.sleep(3)
            except Exception as e:
                time.sleep(5)
                continue
        return None
    
    def fetch_tweets(self, screen_name: str, count: int = 50, since_id: str = None) -> list[dict]:
        """抓取用户推文（GraphQL API）。
        
        Args:
            screen_name: X 用户名（不含 @）
            count: 最大抓取条数
            since_id: 增量更新
        """
        print(f"  🔍 获取 @{screen_name}...")
        
        # 1. Get user ID
        data = self._gql_get(X_USER_BY_SCREEN, {'screen_name': screen_name, 'withSafetyModeUserFields': True})
        if not data:
            print(f"  ❌ 无法获取用户信息")
            return []
        
        try:
            user_id = data['data']['user']['result']['rest_id']
        except (KeyError, TypeError):
            print(f"  ❌ 解析用户 ID 失败")
            return []
        
        print(f"  ✅ 用户 ID: {user_id}")
        
        # 2. Fetch tweets
        all_tweets = []
        cursor = None
        
        while len(all_tweets) < count:
            vars = {
                'userId': user_id,
                'count': min(count - len(all_tweets), 40),
                'includePromotedContent': False,
                'withVoice': True,
                'withV2Timeline': True,
            }
            if cursor:
                vars['cursor'] = cursor
            
            data = self._gql_get(X_USER_TWEETS, vars)
            if not data:
                break
            
            try:
                instructions = data['data']['user']['result']['timeline_v2']['timeline']['instructions']
            except (KeyError, TypeError):
                break
            
            tweets = []
            for instr in instructions:
                if instr.get('type') == 'TimelineAddEntries':
                    for entry in instr.get('entries', []):
                        if since_id and entry.get('entryId', '') == since_id:
                            continue
                        # Extract cursor
                        if entry.get('entryId', '').startswith('cursor-bottom'):
                            cursor = entry.get('content', {}).get('value', '')
                            continue
                        
                        item = entry.get('content', {}).get('itemContent', {})
                        tweet = item.get('tweet_results', {}).get('result', {})
                        tid = tweet.get('rest_id', '')
                        if not tid or tid.startswith('promote'):
                            continue
                        
                        legacy = tweet.get('legacy', {})
                        tweets.append({
                            'id': tid,
                            'text': legacy.get('full_text', ''),
                            'created_at': legacy.get('created_at', ''),
                            'favorite_count': legacy.get('favorite_count', 0),
                            'retweet_count': legacy.get('retweet_count', 0),
                            'reply_count': legacy.get('reply_count', 0),
                        })
            
            all_tweets.extend(tweets)
            print(f"  📥 {len(all_tweets)}/{count}")
            
            if not cursor:
                break
            time.sleep(1)
        
        print(f"  ✅ 完成: {len(all_tweets)} 条推文")
        return all_tweets


def extract_abstracts(tweets: list[dict], handle: str) -> list[dict]:
    """提取推文摘要（缩减版 extract.py）。
    
    对于每条推文:
    - >200 字符: 取前150字 + "…" 作为摘要
    - ≤200 字符: 直接引用
    - 标记方向性关键词（bullish/bearish/neutral）
    """
    abstracts = []
    for t in tweets:
        text = t.get('text', '')
        if not text or len(text.strip()) < 5:
            continue
        
        # 基本方向判断（关键词匹配）
        direction = 'neutral'
        bullish_words = ['突破', '看涨', '底部', '买入', '加仓', '多头', 'bullish', 'buy', 'long', 'moon']
        bearish_words = ['跌破', '看跌', '顶部', '卖出', '减仓', '空头', 'bearish', 'sell', 'short', 'dump']
        
        text_lower = text.lower()
        if any(w in text_lower for w in bullish_words):
            direction = 'bullish'
        if any(w in text_lower for w in bearish_words):
            direction = 'bearish'
        if any(w in text_lower for w in bullish_words) and any(w in text_lower for w in bearish_words):
            direction = 'neutral'
        
        # 摘要（>200字符截断）
        summary = text[:150] + '…' if len(text) > 200 else text
        
        created = t.get('created_at', '')
        # 转换 X 时间格式
        try:
            dt = datetime.strptime(created, '%a %b %d %H:%M:%S %z %Y')
            created_iso = dt.isoformat()
        except:
            created_iso = created
        
        abstracts.append({
            'id': f"tweet_{t.get('id', '')}",
            'author': f"@{handle}",
            'timestamp': created_iso,
            'summary': summary,
            'direction': direction,
            'engagement': {
                'likes': t.get('favorite_count', 0),
                'reposts': t.get('retweet_count', 0),
                'replies': t.get('reply_count', 0),
            },
            'original_length': len(text),
        })
    
    return abstracts


def save_abstracts(handle: str, abstracts: list[dict]):
    """保存摘要到 x_crawler/abstracts/ 目录。"""
    now = datetime.now()
    month_dir = os.path.join(ABSTRACTS_DIR, now.strftime('%Y-%m'))
    os.makedirs(month_dir, exist_ok=True)
    
    out_path = os.path.join(month_dir, f"{handle}.json")
    
    # 读取已有数据（增量合并）
    existing = []
    if os.path.exists(out_path):
        with open(out_path, 'r', encoding='utf-8') as f:
            existing_data = json.load(f)
            existing = existing_data.get('abstracts', [])
    
    existing_ids = {a['id'] for a in existing}
    new_abstracts = [a for a in abstracts if a['id'] not in existing_ids]
    all_abstracts = existing + new_abstracts
    
    data = {
        'month': now.strftime('%Y-%m'),
        'username': f'@{handle}',
        'extracted_at': now.isoformat(),
        'post_count': len(all_abstracts),
        'new_this_run': len(new_abstracts),
        'abstracts': all_abstracts,
    }
    
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    
    print(f"  💾 已保存到 {out_path}")
    print(f"     ├ 原有 {len(existing)} 条")
    print(f"     ├ 新增 {len(new_abstracts)} 条")
    print(f"     └ 总计 {len(all_abstracts)} 条摘要")
    
    return new_abstracts


def update_kb_index(handle: str, count: int):
    """更新 kb_index.json"""
    kb = {'version': '1.0', 'users': {}}
    if os.path.exists(KB_INDEX):
        with open(KB_INDEX, 'r', encoding='utf-8') as f:
            kb = json.load(f)
    
    if 'users' not in kb:
        kb['users'] = {}
    
    user = kb['users'].get(handle, {})
    user['last_crawl'] = datetime.now().isoformat()
    user['total_posts_extracted'] = user.get('total_posts_extracted', 0) + count
    kb['users'][handle] = user
    
    os.makedirs(os.path.dirname(KB_INDEX), exist_ok=True)
    with open(KB_INDEX, 'w', encoding='utf-8') as f:
        json.dump(kb, f, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description='X Crawler — 统一推文抓取+摘要提取')
    parser.add_argument('--handle', required=True, help='X 用户名（不含 @）')
    parser.add_argument('--count', type=int, default=50, help='抓取条数 (默认50)')
    parser.add_argument('--auth-token', help='X auth_token cookie')
    parser.add_argument('--ct0', help='X ct0 cookie')
    parser.add_argument('--extract', action='store_true', help='仅提取摘要（从已有数据）')
    parser.add_argument('--update', action='store_true', help='增量更新（只抓最新推文）')
    parser.add_argument('--no-extract', action='store_true', help='不提取摘要，只存原始数据')
    args = parser.parse_args()
    
    # Token 来源：优先级 命令行 > 环境变量
    auth_token = args.auth_token or os.environ.get('X_AUTH_TOKEN', '')
    ct0 = args.ct0 or os.environ.get('X_CT0', '')
    
    if not auth_token or not ct0:
        print("⚠️  未设置 auth_token 或 ct0。")
        print("   建议: set X_AUTH_TOKEN=xxx && set X_CT0=xxx && python x_crawler.py --handle xxx")
        print("   降级为访客模式（可能受限）...\n")
    
    crawler = XCrawler(auth_token=auth_token, ct0=ct0)
    
    print("=" * 60)
    print(f"  X Crawler — 统一推文抓取")
    print(f"  用户: @{args.handle} | 模式: {'认证' if auth_token and ct0 else '访客'}")
    print("=" * 60)
    
    # 获取已有数据（增量用）
    month_dir = os.path.join(ABSTRACTS_DIR, datetime.now().strftime('%Y-%m'))
    existing_path = os.path.join(month_dir, f"{args.handle}.json")
    since_id = None
    
    if args.update and os.path.exists(existing_path):
        with open(existing_path, 'r', encoding='utf-8') as f:
            existing_data = json.load(f)
        if existing_data.get('abstracts'):
            # 取最新推文 ID 作为 since_id
            latest = max(existing_data['abstracts'], key=lambda a: a.get('timestamp', ''))
            tweet_id = latest.get('id', '').replace('tweet_', '')
            if tweet_id:
                since_id = tweet_id
                print(f"\n  增量模式: 自 {latest.get('timestamp', '')} 之后的新推文")
    
    if not args.extract:
        tweets = crawler.fetch_tweets(args.handle, args.count, since_id=since_id)
        
        if not tweets:
            print("  ❌ 未获取到推文")
            sys.exit(1)
        
        if args.no_extract:
            # 仅存原始数据
            raw_path = os.path.join(os.path.dirname(ABSTRACTS_DIR), f"{args.handle}_raw_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
            with open(raw_path, 'w', encoding='utf-8') as f:
                json.dump(tweets, f, ensure_ascii=False, indent=2)
            print(f"  💾 原始数据保存到 {raw_path}")
            return
        
        # 提取摘要
        abstracts = extract_abstracts(tweets, args.handle)
        new_count = save_abstracts(args.handle, abstracts)
        update_kb_index(args.handle, len(new_count))
    
    else:
        # 仅提取模式：从已有原始数据提取
        raw_path = os.path.join(os.path.dirname(ABSTRACTS_DIR), f"{args.handle}_raw_latest.json")
        if os.path.exists(raw_path):
            with open(raw_path, 'r', encoding='utf-8') as f:
                tweets = json.load(f)
            abstracts = extract_abstracts(tweets, args.handle)
            save_abstracts(args.handle, abstracts)
        else:
            print("  ❌ 未找到原始数据文件")
    
    # 输出统计
    current_file = existing_path if os.path.exists(existing_path) else None
    if current_file:
        with open(current_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        print(f"\n  📊 @{args.handle} 知识库状态:")
        print(f"     ├ 总摘要: {data.get('post_count', 0)} 条")
        print(f"     ├ 看多: {sum(1 for a in data.get('abstracts',[]) if a.get('direction')=='bullish')} 条")
        print(f"     ├ 看空: {sum(1 for a in data.get('abstracts',[]) if a.get('direction')=='bearish')} 条")
        print(f"     └ 中性: {sum(1 for a in data.get('abstracts',[]) if a.get('direction')=='neutral')} 条")


if __name__ == '__main__':
    main()
