"""
量化交易主程序 — 每周一自动运行
规则：
  - 只用 QUANT_BUDGET_EUR (50 EUR) 操作
  - PROTECTED_TICKERS 里的持仓永远不动
  - 量化自己买的仓位按策略管理
"""
import sys
import json
import time
from datetime import datetime
from pathlib import Path
from colorama import init, Fore, Style

init(autoreset=True)

from config import MAX_POSITIONS, MIN_CASH_RESERVE, T212_MODE, PROTECTED_TICKERS, QUANT_BUDGET_EUR, CASH_ETF_TICKER
from strategy import select_targets, check_stop_loss, compute_allocation
from broker import Trading212
from ledger import get_quant_cash, record_buy, record_sell, print_summary
from report import generate_trade_report
import yfinance as yf

# 记录量化策略自己持有的仓位
QUANT_POSITIONS_FILE = Path(__file__).parent / "logs" / "quant_positions.json"


def banner(msg: str):
    print(f"\n{Fore.CYAN}{'='*50}")
    print(f"  {msg}")
    print(f"{'='*50}{Style.RESET_ALL}")


def load_quant_positions() -> list[str]:
    """读取上次量化买入的股票列表"""
    if QUANT_POSITIONS_FILE.exists():
        return json.loads(QUANT_POSITIONS_FILE.read_text())
    return []


def save_quant_positions(tickers: list[str]):
    QUANT_POSITIONS_FILE.parent.mkdir(exist_ok=True)
    QUANT_POSITIONS_FILE.write_text(json.dumps(tickers))


def get_current_prices(tickers: list[str]) -> dict[str, float]:
    if not tickers:
        return {}
    data = yf.download(tickers, period="2d", auto_adjust=True, progress=False)
    prices = {}
    if hasattr(data.columns, "levels"):
        close = data["Close"]
        for t in tickers:
            if t in close.columns:
                prices[t] = float(close[t].dropna().iloc[-1])
    else:
        if tickers:
            prices[tickers[0]] = float(data["Close"].dropna().iloc[-1])
    return prices


def run_weekly():
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    banner(f"量化交易 启动 — {now}")
    print(f"运行模式: {Fore.YELLOW}{T212_MODE.upper()}{Style.RESET_ALL}")
    print(f"策略预算: {Fore.GREEN}{QUANT_BUDGET_EUR} EUR{Style.RESET_ALL}")
    print(f"受保护持仓 (不动): {PROTECTED_TICKERS}")

    broker = Trading212()

    # ── Step 1: 账户状态 ─────────────────────────────────────
    banner("Step 1 / 5  账户状态")
    print_summary()
    quant_cash = get_quant_cash()
    print(f"量化可用现金: {Fore.GREEN}{quant_cash:.2f} EUR{Style.RESET_ALL}")
    all_positions = broker.get_positions()
    # 过滤掉受保护持仓，只看量化管理的
    quant_held = load_quant_positions()
    quant_positions = [p for p in all_positions if p["ticker"] in quant_held]
    quant_tickers = [p["ticker"] for p in quant_positions]
    print(f"量化持仓 ({len(quant_positions)} 只): {quant_tickers or '无'}")
    print(f"受保护持仓 (不动): {[p['ticker'] for p in all_positions if p['ticker'] in PROTECTED_TICKERS]}")

    # ── Step 2: 止损检查（XEON货币市场ETF不做止损）───────────
    banner("Step 2 / 5  止损检查")
    stoploss_positions = [p for p in quant_positions if p["ticker"] != CASH_ETF_TICKER]
    stoploss_tickers = [p["ticker"] for p in stoploss_positions]
    if stoploss_positions:
        prices_now = get_current_prices(stoploss_tickers)
        to_stop = check_stop_loss(stoploss_positions, prices_now)
        if to_stop:
            for ticker in to_stop:
                pos = next((p for p in quant_positions if p["ticker"] == ticker), None)
                proceeds = float(pos["currentPrice"]) * float(pos["quantity"]) if pos else 0
                broker.place_market_sell_all(ticker)
                if proceeds > 0:
                    record_sell(ticker, proceeds)
                time.sleep(2)
                quant_held = [t for t in quant_held if t != ticker]
            save_quant_positions(quant_held)
            time.sleep(3)
            quant_positions = [p for p in broker.get_positions() if p["ticker"] in quant_held]
            quant_tickers = [p["ticker"] for p in quant_positions]
            print(f"止损完成，量化持仓剩余: {quant_tickers}")
        else:
            print("无止损触发")
    else:
        print("量化无持仓，跳过")

    # ── Step 3: 动量选股 ─────────────────────────────────────
    banner("Step 3 / 5  动量选股")
    targets = select_targets()
    if not targets:
        print(f"{Fore.YELLOW}本周无合格标的，保持空仓{Style.RESET_ALL}")
        return

    # ── Step 4: 卖出量化持仓中不在目标列表的 ────────────────
    banner("Step 4 / 5  调仓")
    to_sell = [t for t in quant_tickers if t not in targets]
    if to_sell:
        print(f"需要卖出 (量化持仓): {to_sell}")
        for ticker in to_sell:
            pos = next((p for p in quant_positions if p["ticker"] == ticker), None)
            proceeds = float(pos["currentPrice"]) * float(pos["quantity"]) if pos else 0
            broker.place_market_sell_all(ticker)
            if proceeds > 0:
                record_sell(ticker, proceeds)
            time.sleep(2)
            quant_held = [t for t in quant_held if t != ticker]
        save_quant_positions(quant_held)
        time.sleep(3)
        print("调仓完成")
    else:
        print("无需调仓")

    # ── Step 5: 买入（固定 50 EUR 预算，等权分配）───────────
    banner("Step 5 / 5  买入建仓")
    to_buy = [t for t in targets if t not in quant_tickers]
    if not to_buy:
        print("目标股票均已持有，无需买入")
        return

    # 直接用 main pot 实际余额（用户已将其他资金移至 spending pot）
    quant_cash = broker.get_free_cash()
    allocation = compute_allocation(to_buy, quant_cash, MIN_CASH_RESERVE)
    if not allocation:
        print(f"{Fore.YELLOW}余额不足 ({quant_cash:.2f} EUR)，跳过买入{Style.RESET_ALL}")
        return

    print(f"买入计划 (可用 {quant_cash:.2f} EUR): {allocation}")

    # 从缓存获取价格（选股时已下载，直接复用，不重复请求）
    from data import get_eurusd_rate, get_latest_prices, get_current_price
    from config import T212_EUR_INSTRUMENTS
    eurusd = get_eurusd_rate()

    # 批量取缓存价格
    cached_prices = get_latest_prices(list(allocation.keys()))
    # EUR计价stock需要专门取EUR价格（如SIEGY→ENR.DE）
    for t, yf_t in T212_EUR_INSTRUMENTS.items():
        if t in allocation and t not in cached_prices:
            p = get_current_price(yf_t)
            if p:
                cached_prices[t] = p

    bought = []
    for ticker, amount in allocation.items():
        if amount < 1.0:
            print(f"  {ticker} 分配 {amount:.2f} EUR 低于最低限额，跳过")
            continue
        price = cached_prices.get(ticker)
        try:
            broker.place_market_buy(ticker, amount, price=price, eurusd=eurusd)
            record_buy(ticker, amount)
            bought.append(ticker)
            time.sleep(2)
        except Exception as e:
            print(f"{Fore.RED}  买入 {ticker} 失败: {e}{Style.RESET_ALL}")

    quant_held = list(set(quant_held + bought))
    save_quant_positions(quant_held)

    banner("完成")
    print(f"量化持仓: {Fore.GREEN}{quant_held}{Style.RESET_ALL}")

    # 生成专业分析师格式报告（自动更新 PORTFOLIO_REPORT.md）
    from config import T212_TICKER_MAP
    trade_log = (
        [{"action": "buy", "ticker": t,
          "t212_ticker": T212_TICKER_MAP.get(t, t),
          "amount": allocation.get(t, 0),
          "quantity": round((allocation.get(t, 0) * eurusd) / cached_prices.get(t, 1), 4),
          "price": cached_prices.get(t, 0),
          "reason": "动量排名靠前且价格高于200日均线"} for t in bought] +
        [{"action": "sell", "ticker": t,
          "amount": 0,
          "reason": "不在本周目标列表（动量排名下降）"} for t in to_sell + (to_stop if 'to_stop' in dir() else [])]
    )
    from data import get_ranked_stocks
    signals = get_ranked_stocks()
    generate_trade_report(trade_log, signals_df=signals)

    # 自动推送信号到 Telegram 频道
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).parent.parent / "alphaquant" / "bot"))
        from signal_sender import send_signal_from_run
        quant_mkt_val = sum(p["currentPrice"] * p["quantity"] for p in quant_positions)
        quant_cost    = sum(p["averagePrice"]  * p["quantity"] for p in quant_positions)
        quant_ppl     = quant_mkt_val - quant_cost
        quant_total   = quant_mkt_val + quant_cash
        total_return  = (quant_total / 50.0 - 1) * 100
        send_signal_from_run(
            trade_log=trade_log,
            signals_df=signals,
            quant_pos=quant_positions,
            total_return=total_return,
            quant_total=quant_total,
            quant_ppl=quant_ppl,
            capital_at_risk=quant_cost * 0.08,
        )
        print("Telegram 信号已发送")
    except Exception as e:
        print(f"Telegram 发送失败（不影响交易）: {e}")


def print_execution_ticket(targets: list[str], allocation: dict,
                           quant_held: list[str], quant_cash: float):
    """打印人类可直接执行的操作清单"""
    to_sell = [t for t in quant_held if t not in targets]
    to_buy  = {t: v for t, v in allocation.items() if t not in quant_held}

    print("\n" + "=" * 52)
    print("  本周操作清单 (Execution Ticket)")
    print("=" * 52)
    print(f"  账户余额: {quant_cash:.2f} EUR  |  操作时间: 周一 16:30 CET")
    print("-" * 52)

    if to_sell:
        print("\n  [卖出] 清仓以下持仓（在 T212 全部卖出）:")
        for t in to_sell:
            print(f"    SELL  {t}  -> 全仓清仓")
    else:
        print("\n  [卖出] 无需卖出")

    print()
    if to_buy:
        investable = quant_cash - MIN_CASH_RESERVE
        print(f"  [买入] 可用资金 {investable:.2f} EUR，等权分配:")
        for t, amt in to_buy.items():
            print(f"    BUY   {t:<8}  {amt:.2f} EUR")
    else:
        print("  [买入] 目标持仓均已持有，无需买入")

    print(f"\n  [保留现金] {MIN_CASH_RESERVE:.2f} EUR（缓冲，不操作）")
    print("=" * 52)


def dry_run():
    banner(f"干跑模式 (仅选股，不下单) — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    from ledger import get_quant_cash
    quant_held_file = Path(__file__).parent / "logs" / "quant_positions.json"
    quant_held = json.loads(quant_held_file.read_text()) if quant_held_file.exists() else []
    quant_cash = get_quant_cash()

    targets = select_targets(quant_held)
    allocation = compute_allocation(targets, quant_cash, MIN_CASH_RESERVE)

    print_execution_ticket(targets, allocation, quant_held, quant_cash)


def write_error_flag(msg: str):
    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(exist_ok=True)
    (log_dir / "last_error.txt").write_text(f"{datetime.now()}\n{msg}\n", encoding="utf-8")


if __name__ == "__main__":
    if "--dry-run" in sys.argv:
        dry_run()
    else:
        try:
            run_weekly()
        except KeyboardInterrupt:
            print("\n已手动终止")
        except Exception as e:
            msg = str(e)
            print(f"{Fore.RED}运行出错: {msg}{Style.RESET_ALL}")
            write_error_flag(msg)
            if "ConnectionError" in type(e).__name__ or "Timeout" in type(e).__name__ or "403" in msg:
                print(f"\n{Fore.YELLOW}疑似网络问题，如果你在中国请检查 VPN。{Style.RESET_ALL}")
            raise SystemExit(1)
