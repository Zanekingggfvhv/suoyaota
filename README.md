# 锁妖塔 SuoYaoTa — 量化因子共识引擎

从99个加密KOL推文中炼出87个量化因子，全市场（A股/港股/加密/期货/概念板块）一键跑共识。

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. A 股（基本面+因子共识+Wyckoff量价）
python quant_factors/run_consensus.py 600519 --fun --no-open

# 3. 概念板块（产业链结构+因子共识）
python quant_factors/run_consensus.py 光模块 --no-open

# 4. 加密（99人共识）
python quant_factors/run_consensus.py BTCUSDT --no-open

# 5. 期货
python quant_factors/run_consensus.py IF --no-open
```

## 8 大分析版块

每次运行输出：

| # | 版块 | 说明 |
|---|------|------|
| 1 | 因子共识 | 87因子的方向+bias+多空判决 |
| 2 | Wyckoff 量价 | 13个量价信号触发情况 |
| 3 | 基本面评分 | 估值/质量/成长/安全四维 |
| 4 | 板块热度 | 概念/行业涨跌排行 |
| 5 | 研报情绪 | 分析师评级共识 |
| 6 | Serenity 视角 | 产业链拆解+上市公司+市占率 |
| 7 | Mistery 视角 | 进场条件检查+综合裁决 |
| 8 | 数据刷新 | OHLC/宏观数据更新状态 |

## Claude Code / Codex 使用

将此仓库安装为 Codex skill：

```bash
cd ~/.reasonix/skills/
git clone https://github.com/Zanekingggfvhv/suoyaota.git
```

然后在 Claude Code / Reasonix Codex 中：

```
/skill suoyaota 600519 --fun
```

## 文件结构

```
suoyaota/
├── quant_factors/
│   ├── run_consensus.py       # 主入口
│   ├── supply_chain.py        # 产业链知识库
│   ├── fundamental_engine.py  # 基本面引擎
│   ├── feature_engine.py      # 106技术指标
│   ├── capabilities/          # 100因子评估器
│   │   ├── wyckoff.py         # Wyckoff量价13因子
│   │   └── *.py               # 87原始因子
│   ├── backtest.py            # IC回测
│   └── ...
├── bridge.py                  # 全桥接（锁妖塔+CFFEX）
├── mistery_quantifier.py     # Mistery规则量化
└── x_crawler.py              # X推文爬虫
```

## 注意

- 首次运行需联网获取行情数据
- 概念板块数据来源同花顺(THS)
- A股数据来源东方财富/Sina Finance
- 免责声明：研究工具，不构成投资建议
