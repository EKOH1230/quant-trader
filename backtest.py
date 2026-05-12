"""
回测脚本（升级版）
- 使用直接 HTTP 请求获取数据（不依赖 yfinance）
- 包含 Whipsaw（均线磨损）分析
- 包含 XEON 空仓期收益模拟
运行方式: python backtest.py
"""
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from config import (
    UNIVERSE, MOMENTUM_PERIOD, MA_FILTER_PERIOD, MAX_POSITIONS,
    MA_BUFFER_PCT, MA_SHORT, MA_MID, MAX_PER_SECTOR, SECTOR_MAP,
    CASH_ETF_YF, CASH_ETF_TICKER
)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}


def fetch_history(ticker: str, start: str, end: str) -> pd.Series | None:
    t_start = int(datetime.strptime(start, "%Y-%m-%d").timestamp())
    t_end = int(datetime.strptime(end, "%Y-%m-%d").timestamp())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
           f"?interval=1d&period1={t_start}&period2={t_end}")
    try:
        r = requests.get(url, headers=HEADERS, timeout=10)
        if r.status_code != 200:
            return None
        result = r.json()["chart"]["result"]
        if not result:
            return None
        ts = result[0]["timestamp"]
        closes = result[0]["indicators"]["quote"][0]["close"]
        dates = pd.to_datetime(ts, unit="s").normalize()
        s = pd.Series(closes, index=dates, name=ticker, dtype=float).dropna()
        return s
    except Exception:
        return None


def backtest(start_date: str = "2022-01-01", initial_cash: float = 50.0,
             use_xeon: bool = True, label: str = ""):
    end_date = datetime.today().strftime("%Y-%m-%d")
    title = label or f"回测期: {start_date} -> {end_date}"
    print(f"\n{'='*60}")
    print(f"  {title}  (初始资金: {initial_cash} EUR)")
    print(f"{'='*60}")

    # 下载所有数据
    all_tickers = UNIVERSE + ([CASH_ETF_YF] if use_xeon else [])
    print(f"下载 {len(all_tickers)} 只股票数据...")
    series_list = []
    for ticker in all_tickers:
        s = fetch_history(ticker, start_date, end_date)
        if s is not None:
            series_list.append(s)

    if not series_list:
        print("数据获取失败")
        return

    prices = pd.concat(series_list, axis=1)
    # 前向填充：处理节假日/非交易日导致的NaN（欧洲股票与美股交易日不完全一致）
    prices = prices.ffill().dropna(how="all")

    # 重命名 XEON.DE -> XEON
    if CASH_ETF_YF in prices.columns:
        prices = prices.rename(columns={CASH_ETF_YF: CASH_ETF_TICKER})

    cash = initial_cash
    holdings: dict[str, float] = {}
    portfolio_values = [initial_cash]
    dates_list = []
    whipsaw_events = []   # (date, ticker, action, pnl_pct)
    entry_prices: dict[str, float] = {}

    rebalance_dates = prices.resample("W-MON").last().index
    min_len = MA_FILTER_PERIOD + MOMENTUM_PERIOD + 5

    for rb_date in rebalance_dates:
        if rb_date not in prices.index:
            # 找最近的交易日价格
            valid = prices[prices.index <= rb_date]
            if valid.empty:
                continue
            rb_date_actual = valid.index[-1]
        else:
            rb_date_actual = rb_date

        hist = prices[prices.index <= rb_date_actual]
        if len(hist) < min_len:
            continue

        # 计算信号
        signals = []
        for ticker in [t for t in UNIVERSE if t in prices.columns]:
            s = hist[ticker].dropna()
            if len(s) < min_len:
                continue
            latest = float(s.iloc[-1])
            ma200 = float(s.tail(MA_FILTER_PERIOD).mean())
            ma5 = float(s.tail(MA_SHORT).mean())
            ma20 = float(s.tail(MA_MID).mean())
            mom = (float(s.iloc[-6]) / float(s.iloc[-(MOMENTUM_PERIOD + 5)]) - 1) * 100
            vol = float(s.pct_change().dropna().tail(MOMENTUM_PERIOD).std()) * np.sqrt(252) * 100
            score = mom / vol if vol > 0 else 0
            above = (latest > ma200 * (1 - MA_BUFFER_PCT)) and (ma5 > ma20)
            if above:
                signals.append((ticker, score, latest))

        signals.sort(key=lambda x: x[1], reverse=True)
        sector_cnt: dict[str, int] = {}
        targets = []
        for t, sc, pr in signals:
            sec = SECTOR_MAP.get(t, "other")
            if sector_cnt.get(sec, 0) >= MAX_PER_SECTOR:
                continue
            targets.append(t)
            sector_cnt[sec] = sector_cnt.get(sec, 0) + 1
            if len(targets) >= MAX_POSITIONS:
                break

        # 空仓期转入 XEON
        if not targets and use_xeon and CASH_ETF_TICKER in prices.columns:
            targets = [CASH_ETF_TICKER]

        # 卖出不在目标列表的持仓
        for t in list(holdings):
            if t not in targets:
                # 用实际交易日价格，避免NaN导致仓位凭空消失
                row = prices[prices.index <= rb_date_actual][t].dropna()
                p = float(row.iloc[-1]) if not row.empty else 0.0
                if p > 0:
                    sell_val = holdings[t] * p
                    cash += sell_val
                    # Whipsaw 检测：买入后短期内就卖出且亏损超过3%
                    if t in entry_prices:
                        pnl_pct = (p / entry_prices[t] - 1) * 100
                        if pnl_pct < -3:
                            whipsaw_events.append({
                                "date": rb_date_actual.strftime("%Y-%m-%d"),
                                "ticker": t,
                                "entry": round(entry_prices[t], 2),
                                "exit": round(p, 2),
                                "pnl_pct": round(pnl_pct, 1),
                            })
                        del entry_prices[t]
                del holdings[t]

        # 买入新目标
        if targets:
            investable = cash - 2.0
            if investable > 0:
                per = investable / len(targets)
                for t in targets:
                    if t not in holdings and per >= 1:
                        row = prices[prices.index <= rb_date_actual][t].dropna()
                        p = float(row.iloc[-1]) if not row.empty else 0.0
                        if p > 0:
                            holdings[t] = per / p
                            entry_prices[t] = p
                            cash -= per

        # 记录组合总值
        total = cash
        for t, qty in holdings.items():
            row = prices[prices.index <= rb_date_actual][t].dropna()
            p = float(row.iloc[-1]) if not row.empty else 0.0
            total += qty * p
        portfolio_values.append(total)
        dates_list.append(rb_date_actual)

    # 计算结果
    if not dates_list:
        print("回测数据不足")
        return

    final = portfolio_values[-1]
    ret = (final / initial_cash - 1) * 100
    s = pd.Series(portfolio_values[1:], index=dates_list)
    wr = s.pct_change(fill_method=None).dropna()
    sharpe = (wr.mean() / wr.std()) * np.sqrt(52) if wr.std() > 0 else 0
    mdd = ((s / s.cummax()) - 1).min() * 100

    # SPY 基准
    spy = fetch_history("SPY", start_date, end_date)
    spy_ret = ((float(spy.iloc[-1]) / float(spy.iloc[0])) - 1) * 100 if spy is not None else 0

    print(f"\n  最终资产  : {final:.2f} EUR")
    print(f"  策略收益  : {ret:+.1f}%")
    print(f"  SPY基准   : {spy_ret:+.1f}%")
    print(f"  超额收益  : {ret - spy_ret:+.1f}%")
    print(f"  夏普比率  : {sharpe:.2f}")
    print(f"  最大回撤  : {mdd:.1f}%")

    # Whipsaw 分析
    print(f"\n  [均线磨损 (Whipsaw) 分析]")
    print(f"  假突破止损次数: {len(whipsaw_events)} 次")
    if whipsaw_events:
        total_loss = sum(e["pnl_pct"] for e in whipsaw_events)
        print(f"  合计损耗       : {total_loss:.1f}% (各仓位损耗之和，非组合级别)")
        print(f"  明细:")
        for e in whipsaw_events:
            print(f"    {e['date']}  {e['ticker']:<6}  "
                  f"买{e['entry']:.1f} -> 卖{e['exit']:.1f}  "
                  f"({e['pnl_pct']:+.1f}%)")
    else:
        print("  无显著假突破事件（策略均线过滤有效）")


if __name__ == "__main__":
    # 2022年熊市专项验证（只看2022全年）
    backtest("2022-01-01", initial_cash=50.0,
             label="2022年熊市验证 (含XEON空仓收益)", use_xeon=True)
    # 全周期对比（2022至今）
    backtest("2020-01-01", initial_cash=50.0,
             label="2020-2026全周期对比", use_xeon=True)
