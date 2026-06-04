"""
Supply Chain Module — 产业链客观数据层

供 run_consensus.py --fun 调用。输入概念板块名，输出：
- 产业链上下游结构
- 各环节核心上市公司（代码+市占率+壁垒）
- 实时行情（Sina API）

不包含任何主观观点/交易建议。
"""
import json, os, urllib.request
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(os.path.dirname(BASE), '.serenity_cache')

# ── 产业链知识库（客观事实） ──
# 来源：行业研究报告、公司年报、公开数据
# 每项包含：环节→公司列表→(代码, 壁垒, 市占率)

CHAINS = {

    '光模块': {
        'label': '光模块 / CPO',
        'super_trend': 'AI数据中心光互连带宽需求每2年翻倍，光模块从400G→800G→1.6T持续升级',
        'upstream': [
            ('光芯片/电芯片', [
                ('300308', '中际旭创', '全球光模块份额#1(~25%)', '800G/1.6T量产进度领先'),
                ('300502', '新易盛', '国内光模块#2', '硅光技术布局领先'),
            ]),
            ('光器件/透镜', [
                ('300394', '天孚通信', '光器件精密制造龙头', 'FA/MT插芯/透镜全系列'),
                ('300620', '光库科技', '铌酸锂调制器', '薄膜铌酸锂技术壁垒高'),
            ]),
        ],
        'midstream': [
            ('光模块封装', [
                ('002281', '光迅科技', '国内光器件#1', '芯片+器件+模块全链条'),
                ('600498', '烽火通信', '通信系统+光模块', '系统设备商出身的下游'),
            ]),
        ],
        'downstream': [
            ('AI数据中心/云计算', [
                ('300308', '中际旭创', '—', 'AI客户订单占比>60%'),
            ]),
        ],
        'bottleneck': '光芯片（尤其是100G EML/硅光）是第1层瓶颈；CW光源/铌酸锂调制器是第2层。',
    },

    'CPO': {'_alias': '光模块'},

    '芯片概念': {
        'label': '半导体 / 芯片',
        'super_trend': 'AI算力需求拉动先进制程，国产替代从设计到制造到封测全链条推进',
        'upstream': [
            ('EDA/IP', [
                ('—', '华大九天', '国产EDA#1(~10%)', 'Analog全流程工具链'),
            ]),
            ('半导体设备', [
                ('002371', '北方华创', '综合设备平台#1', '刻蚀/薄膜/清洗全覆盖'),
                ('688012', '中微公司', 'CCP刻蚀国产#1(~20%)', '等离子体源技术壁垒'),
            ]),
            ('半导体材料', [
                ('688126', '沪硅产业', '300mm大硅片#1', '大规模硅片制造'),
                ('688019', '安集科技', 'CMP抛光液国产#1(~25%)', '纳米级颗粒分散技术'),
            ]),
        ],
        'midstream': [
            ('晶圆代工', [
                ('688981', '中芯国际', '大陆代工#1', 'N+2先进制程追赶中'),
            ]),
            ('封装测试', [
                ('600584', '长电科技', '封测国产#1(~12%)', '先进封装(CoWoS/FCBGA)'),
                ('002156', '通富微电', '封测国产#2', 'AMD封测主力供应商'),
            ]),
        ],
        'downstream': [
            ('芯片设计', [
                ('603501', '韦尔股份', 'CIS传感器全球#3', '汽车+手机CIS'),
                ('300661', '圣邦股份', '模拟芯片国产#1', '信号链+电源管理'),
            ]),
        ],
        'bottleneck': '设备是第1层瓶颈（光刻机/刻蚀/薄膜）；制造端先进制程产能是第2层。',
    },

    '第三代半导体': {
        'label': '第三代半导体 / 碳化硅',
        'super_trend': '800V高压平台+AI服务器电源需求爆发，SiC器件渗透率从5%向30%跃升',
        'upstream': [
            ('SiC衬底', [
                ('—', '天岳先进', '导电型SiC衬底国产#1(~15%)', '8英寸量产进度领先'),
                ('—', '天科合达', 'SiC衬底国产#2', '中科院背景'),
            ]),
        ],
        'midstream': [
            ('SiC外延+器件', [
                ('600745', '闻泰科技', '功率半导体+SiC', '安世半导体SiC二极管'),
                ('688396', '华润微', '功率半导体IDM', 'SiC Mosfet量产'),
            ]),
        ],
        'downstream': [
            ('新能源车/光伏/服务器电源', [
                ('300274', '阳光电源', '逆变器全球#1', 'SiC器件优先使用者'),
            ]),
        ],
        'bottleneck': '衬底是第1层瓶颈（PVT法生长速度慢、良率低）；外延+器件设计是第2层。',
    },

    '机器人概念': {
        'label': '机器人 / 人形机器人',
        'super_trend': 'AI+人口老龄化+制造业升级，特斯拉Optimus量产预期带动全产业链',
        'upstream': [
            ('减速器', [
                ('688017', '绿的谐波', '谐波减速器国产~60%', '齿形设计+材料工艺壁垒'),
                ('002472', '双环传动', 'RV减速器国产替代龙头', '精密齿轮加工'),
            ]),
            ('伺服系统', [
                ('300124', '汇川技术', '伺服国产~25%', '算法+驱动+电机一体化'),
            ]),
            ('传感器/视觉', [
                ('688322', '奥比中光', '3D视觉传感器国产~30%', '芯片+算法+光学全栈'),
            ]),
        ],
        'midstream': [
            ('本体/集成', [
                ('002747', '埃斯顿', '工业机器人国产#1', '核心部件自主化率最高'),
                ('300024', '机器人', '中科院背景', '特种机器人+产线集成'),
            ]),
        ],
        'downstream': [
            ('人形机器人(前沿)', [
                ('002050', '三花智控', '热管理→旋转执行器', 'Optimust热管理潜在供应商'),
                ('601689', '拓普集团', '底盘→直线执行器', '一体化压铸+执行器'),
                ('603728', '鸣志电器', '空心杯电机国产~30%', '人形手指关节核心微电机'),
            ]),
        ],
        'bottleneck': '减速器/空心杯电机是第1层瓶颈；一体化执行器是第2层（A股映射少）。',
    },

    '碳化硅': {'_alias': '第三代半导体'},
    '先进封装': {'_alias': '芯片概念'},
    'PCB': {'_alias': '芯片概念'},
    'HBM': {'_alias': '芯片概念'},
    '存储芯片': {'_alias': '芯片概念'},
    '算力': {'_alias': '芯片概念'},
    '芯片': {'_alias': '芯片概念'},
    '半导体': {'_alias': '芯片概念'},
    '封测': {'_alias': '芯片概念'},
    '人工智能': {'_alias': '芯片概念'},
    '机器人': {'_alias': '机器人概念'},

    '白酒概念': {
        'label': '白酒',
        'super_trend': '消费复苏+库存周期见底+高端白酒需求刚性',
        'upstream': [
            ('原料/酿造', [
                ('600519', '贵州茅台', '高端白酒#1', '品牌壁垒极高，金融属性'),
                ('000858', '五粮液', '高端白酒#2', '浓香型龙头'),
            ]),
        ],
        'midstream': [
            ('次高端/区域酒', [
                ('000568', '泸州老窖', '国窖1573品牌力强', '高端+次高端双轮驱动'),
                ('600809', '山西汾酒', '清香型龙头', '全国化扩张中'),
            ]),
        ],
        'downstream': [
            ('经销/零售', [
                ('—', '—', '—', '—'),
            ]),
        ],
        'bottleneck': '高端产能（茅台5年+基酒储存周期）是第1层瓶颈；品牌心智是第2层。',
    },

    '光伏概念': {
        'label': '光伏',
        'super_trend': '全球能源转型+光伏发电成本已低于煤电，装机量持续增长',
        'upstream': [
            ('硅料', [
                ('600438', '通威股份', '硅料全球#1(~25%)', '成本领先+产能最大'),
            ]),
            ('硅片', [
                ('601012', '隆基绿能', '硅片全球#1(~30%)', 'HPBC技术路线'),
            ]),
        ],
        'midstream': [
            ('电池片/组件', [
                ('002459', '晶澳科技', '组件全球#3', '垂直一体化'),
                ('688599', '天合光能', '组件全球#2', '分布式+支架'),
            ]),
        ],
        'downstream': [
            ('逆变器/储能', [
                ('300274', '阳光电源', '逆变器全球#1(~30%)', '储能系统集成第二曲线'),
            ]),
        ],
        'bottleneck': '硅料产能周期波动大；TOPCon/HJT/钙钛矿技术路线竞争中。',
    },
}


def resolve_chain(name):
    """解析别名链"""
    seen = set()
    while name in CHAINS:
        entry = CHAINS.get(name, {})
        if not isinstance(entry, dict):
            break
        if '_alias' not in entry:
            break
        if name in seen:
            break
        seen.add(name)
        name = entry['_alias']
    return CHAINS.get(name)


def get_realtime_price(code):
    """通过 Sina API 获取实时价格（不依赖东方财富）"""
    if not code or code == '—': return None
    prefix = 'sz' if code.startswith('3') or code.startswith('0') else 'sh'
    url = f'https://hq.sinajs.cn/list={prefix}{code}'
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0',
            'Referer': 'https://finance.sina.com.cn/',
        })
        raw = urllib.request.urlopen(req, timeout=5).read().decode('gbk', 'ignore')
        parts = raw.split('=')[1].strip('"').split(',')
        if len(parts) > 3 and parts[3]:
            return {
                'price': float(parts[3]),
                'change_pct': (float(parts[3]) - float(parts[2])) / float(parts[2]) * 100 if parts[2] else 0,
                'high': float(parts[4]),
                'low': float(parts[5]),
            }
    except:
        return None


def print_supply_chain(name):
    """打印产业链结构（供 run_consensus.py --fun 调用）"""
    chain = resolve_chain(name)
    if not chain:
        print(f'  ⚠️ 未收录「{name}」的产业链数据')
        return False

    print(f'\n{"="*60}')
    price = f'  SUPPLY CHAIN — {chain["label"]}  |  {datetime.now().strftime("%m-%d %H:%M")}'
    print(price)
    print(f'{"="*60}')
    print(f'  趋势: {chain["super_trend"]}')
    print(f'  核心瓶颈: {chain["bottleneck"]}')

    for layer_key, layer_label in [('upstream', '上游'), ('midstream', '中游'), ('downstream', '下游')]:
        sections = chain.get(layer_key, [])
        if not sections:
            continue
        print(f'\n  ── {layer_label} ──')
        for section_name, companies in sections:
            print(f'  {section_name}:')
            for row in companies:
                code, cname, share, moat = row if len(row) == 4 else (*row, '')
                live = get_realtime_price(code) if code and code != '—' else None
                if live:
                    arrow = '🔴' if live['change_pct'] < 0 else '🟢'
                    print(f'    {arrow} {code} {cname:12s} {live["price"]:>6.2f} {live["change_pct"]:+5.1f}%')
                    print(f'         {share:25s} | {moat}')
                else:
                    print(f'         {cname:15s} {share:25s} | {moat}')

    print()
    return True


# 如果独立运行，打印所有已收录的产业链
if __name__ == '__main__':
    import sys
    name = sys.argv[1] if len(sys.argv) > 1 else ''
    if name:
        print_supply_chain(name)
    else:
        count = sum(1 for k,v in CHAINS.items() if '_alias' not in v)
        print(f'\n已收录产业链 ({count} 条):')
        for k, v in sorted(CHAINS.items()):
            if '_alias' not in v:
                label = v.get('label', k)
                print(f'  {k:20s} → {label}')
