"""
量化资金账本
独立追踪量化策略的专属资金，与账户其他资金完全隔离
"""
import json
from pathlib import Path
from datetime import datetime

ROOT_DIR    = Path(__file__).parent
LEDGER_FILE = ROOT_DIR / "logs" / "ledger.json"


def _load() -> dict:
    if LEDGER_FILE.exists():
        return json.loads(LEDGER_FILE.read_text(encoding="utf-8"))
    return {"quant_cash": 0.0, "log": []}


def _save(data: dict):
    LEDGER_FILE.parent.mkdir(exist_ok=True)
    LEDGER_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def get_quant_cash() -> float:
    """返回量化策略当前可用现金"""
    return _load()["quant_cash"]


def deposit(amount: float, note: str = "初始注资"):
    """向量化账本注入资金（你手动转入时调用）"""
    data = _load()
    data["quant_cash"] += amount
    data["log"].append({
        "time": datetime.now().isoformat(),
        "type": "deposit",
        "amount": +amount,
        "note": note,
        "balance": data["quant_cash"]
    })
    _save(data)
    print(f"注资 +{amount:.2f} EUR → 量化余额: {data['quant_cash']:.2f} EUR")


def record_buy(ticker: str, amount: float):
    """记录买入，扣减量化现金"""
    data = _load()
    data["quant_cash"] -= amount
    data["log"].append({
        "time": datetime.now().isoformat(),
        "type": "buy",
        "ticker": ticker,
        "amount": -amount,
        "note": f"买入 {ticker}",
        "balance": data["quant_cash"]
    })
    _save(data)


def record_sell(ticker: str, proceeds: float):
    """记录卖出，收益回归量化账本（含盈亏）"""
    data = _load()
    data["quant_cash"] += proceeds
    data["log"].append({
        "time": datetime.now().isoformat(),
        "type": "sell",
        "ticker": ticker,
        "amount": +proceeds,
        "note": f"卖出 {ticker}",
        "balance": data["quant_cash"]
    })
    _save(data)
    print(f"卖出 {ticker} 回笼 {proceeds:.2f} EUR → 量化余额: {data['quant_cash']:.2f} EUR")


def print_summary():
    data = _load()
    print(f"\n{'='*40}")
    print(f"  量化账本摘要")
    print(f"{'='*40}")
    print(f"  当前可用: {data['quant_cash']:.2f} EUR")
    print(f"  历史记录: {len(data['log'])} 条")
    if data["log"]:
        first = data["log"][0]
        print(f"  首次注资: {first['time'][:10]}  {first['amount']:.2f} EUR")
    print(f"{'='*40}")
