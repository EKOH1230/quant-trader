import os
from dotenv import load_dotenv

load_dotenv()

# Trading212 设置
T212_KEY_ID = os.getenv("T212_KEY_ID", "")
T212_SECRET = os.getenv("T212_SECRET", "")
T212_MODE = os.getenv("T212_MODE", "demo")
T212_BASE_URL = (
    "https://live.trading212.com" if T212_MODE == "live"
    else "https://demo.trading212.com"
)

# 策略设置
MAX_POSITIONS = 5
MOMENTUM_PERIOD = 90        # 动量计算天数（约3个月）
MA_FILTER_PERIOD = 200      # 长期均线
MA_BUFFER_PCT = 0.03        # 3% 缓冲区：跌破均线3%才算真正走弱（建议3）
MA_SHORT = 5                # 短期均线（双均线过滤）
MA_MID = 20                 # 中期均线（双均线过滤）
ROTATION_THRESHOLD = 0.02   # 新标的动量领先不足2%则不换仓（节省FX成本）
MAX_PER_SECTOR = 2          # 每个子行业最多入选几只

# 候选股票池 + 子行业分类（用于集中度控制）
UNIVERSE = [
    "AAPL", "MSFT", "NVDA", "GOOGL", "META", "AMZN",
    "MU", "AMD", "TSM", "AVGO", "AMAT", "LRCX",
    "ASML", "SAP", "LVMUY", "SIEGY",
]
# 注意：SPY/QQQ/XLK/SOXX 等美国上市ETF因EU PRIIPS法规无法在T212交易，已移除

SECTOR_MAP = {
    "AAPL": "tech_mega", "MSFT": "tech_mega", "GOOGL": "tech_mega",
    "META": "tech_mega", "AMZN": "tech_mega",
    "NVDA": "semiconductor", "MU": "semiconductor", "AMD": "semiconductor",
    "TSM": "semiconductor", "AVGO": "semiconductor",
    "AMAT": "semiconductor", "LRCX": "semiconductor", "ASML": "semiconductor",
    "SAP": "enterprise_sw",
    "LVMUY": "luxury", "SIEGY": "industrial",
}

# T212 EUR计价instrument对应Yahoo Finance价格ticker（用于计算购买股数）
# 这些instrument在T212上是EUR计价，需要用EUR价格来计算股数
T212_EUR_INSTRUMENTS = {
    "SIEGY": "ENR.DE",   # Siemens Energy 德国股，EUR计价
    "XEON":  "XEON.DE",  # EUR货币市场ETF
}
# 所有其他ticker均为USD计价，用EUR/USD汇率换算

# 空仓期现金管理：转入欧元货币市场ETF白嫖无风险利息
# XEON = Xtrackers II EUR Overnight Rate Swap UCITS ETF（年化约3.5-4%）
CASH_ETF_TICKER = "XEON"          # 策略内部代码
CASH_ETF_YF = "XEON.DE"           # Yahoo Finance 查价用
CASH_ETF_NAME = "XEON (EUR货币市场ETF)"

# Trading212 实际下单代码映射表
# 原因：T212使用自己的instrument代码，部分与Yahoo Finance/通用代码不同
T212_TICKER_MAP = {
    "AAPL":  "AAPL_US_EQ",
    "MSFT":  "MSFT_US_EQ",
    "NVDA":  "NVDA_US_EQ",
    "GOOGL": "GOOGL_US_EQ",
    "META":  "FB_US_EQ",      # T212仍用旧代码FB
    "AMZN":  "AMZN_US_EQ",
    "MU":    "MU_US_EQ",
    "AMD":   "AMD_US_EQ",
    "TSM":   "TSM_US_EQ",
    "AVGO":  "AVGO_US_EQ",
    "AMAT":  "AMAT_US_EQ",
    "LRCX":  "LRCX_US_EQ",
    "ASML":  "ASML_US_EQ",
    "SAP":   "SAP_US_EQ",
    "LVMUY": "LVMUY_US_EQ",
    "SIEGY": "ENRd_EQ",       # Siemens Energy 德国股
    "QQQ":   "QQQ_EQ",
    "SPY":   "IVV_EQ",        # T212无SPY，用iShares Core S&P500替代
    "XLK":   "XLK_EQ",
    "SOXX":  "SMGBl_EQ",      # T212无SOXX，用VanEck Semiconductor替代
    "XEON":  "DBXTd_EQ",      # Xtrackers II EUR Overnight Rate Swap (Acc)
}

# 风控
STOP_LOSS_PCT = 0.08
MIN_CASH_RESERVE = 2.0
QUANT_BUDGET_EUR = 50.0

# 受保护持仓（手动买入，量化策略绝对不动）
# 填入你在 T212 中手动持有、不希望量化程序碰的 instrument 代码
# 例如: {"AAPL_US_EQ", "MSFT_US_EQ"}
PROTECTED_TICKERS: set = set()  # 默认空集合，按需自行添加
