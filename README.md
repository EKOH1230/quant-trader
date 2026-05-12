# 📈 Quant Momentum Trader

一个基于 **动量轮动 + 双均线过滤** 的全自动量化交易系统，对接 Trading212 实盘 API，每周一自动执行选股、调仓、下单。

> 这是个人学习/实验项目，面向有兴趣的朋友开放。不构成任何投资建议，使用风险自负。

---

## 策略逻辑

| 步骤 | 说明 |
|------|------|
| 选股 | 计算全 Universe 的**风险调整动量**（90日收益率 ÷ 年化波动率） |
| 过滤 | 股价必须在 200日均线上方（含 3% 缓冲区），且 5日均线 > 20日均线 |
| 集中度 | 同一子行业最多入选 2 只，总持仓 ≤ 5 只 |
| 止损 | 每只持仓亏损超过平均入场价 **8%** 自动市价清仓 |
| 空仓期 | 全部标的低于均线时，资金转入 XEON 欧元货币市场 ETF（~3.5–4% 年化） |

**Universe（16只）**：AAPL · MSFT · NVDA · GOOGL · META · AMZN · MU · AMD · TSM · AVGO · AMAT · LRCX · ASML · SAP · LVMUY · SIEGY

---

## 回测结果（2022–2026）

| 指标 | 量化策略 | 对比 SPY |
|------|----------|----------|
| 累计收益 | +177.2% | +55.3% |
| 年化夏普 | 1.68 | — |
| 最大回撤 | -23.7% | -25.4% |
| 超额收益 | **+121.9%** | — |

> 历史回测不代表未来表现。

---

## 快速开始

### 1. 环境要求

- Python 3.10+
- Trading212 账户（LIVE 或 DEMO）

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 配置密钥

复制 `.env.example` 为 `.env`，填入你的 API 密钥：

```bash
cp .env.example .env
```

```env
# Trading212 API Key（在 T212 App → Settings → API 生成）
T212_KEY_ID=你的KEY
T212_SECRET=你的SECRET
T212_MODE=demo           # demo = 模拟盘，live = 实盘

# 可选：Twelve Data API Key（数据源，没有则自动用 Yahoo Finance）
TWELVE_DATA_KEY=
```

### 4. 设置受保护持仓（可选）

编辑 `config.py`，把你手动买入、不希望程序碰的持仓填进去：

```python
PROTECTED_TICKERS = {"AAPL_US_EQ", "MSFT_US_EQ"}  # T212 instrument 代码
```

### 5. 初始化资金账本

```bash
python -c "from ledger import deposit; deposit(50.0, '初始注资')"
```

---

## 运行

```bash
# 模拟运行（只选股，不下单，看看会做什么）
python run.py --dry-run

# 实际交易（每周一 16:30 CET 市场开盘后运行）
python run.py

# 回测
python backtest.py

# 生成周报（不交易）
python report.py --weekly
```

---

## 文件结构

```
quant_trader/
├── config.py          # 策略参数、Universe、T212代码映射
├── data.py            # 行情数据（Twelve Data 主源 + Yahoo Finance 备用）
├── strategy.py        # 选股逻辑、止损检查、仓位分配
├── broker.py          # Trading212 API 封装
├── ledger.py          # 量化资金账本（与账户其他资金隔离）
├── run.py             # 主程序（每周一运行）
├── backtest.py        # 历史回测
├── report.py          # 生成 HTML/Markdown 分析报告
├── logs/              # 运行时数据（自动创建，已 gitignore）
│   ├── ledger.json
│   ├── quant_positions.json
│   └── reports/
└── .env               # 密钥（自行创建，不上传）
```

---

## 注意事项

- **EU 用户**：由于 PRIIPS 法规，SPY/QQQ/XLK/SOXX 等美国上市 ETF 无法在 Trading212 交易，已从 Universe 移除
- **T212 Instrument 代码**：T212 使用自己的代码（如 `MU_US_EQ`、`FB_US_EQ`），与 Yahoo Finance 代码不同，映射表在 `config.py`
- **市价单精度**：T212 市价单只接受 `quantity`（股数），最多 4 位小数
- **汇率换算**：EUR 预算 → USD 下单数量自动通过 EUR/USD 实时汇率换算

---

## 免责声明

本项目仅供学习和研究使用。量化策略存在亏损风险，历史回测不代表未来表现。使用本程序进行实盘交易所产生的任何盈亏，由使用者自行承担。
