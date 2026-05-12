import pandas as pd
from config import (
    MAX_POSITIONS, STOP_LOSS_PCT, MOMENTUM_PERIOD,
    MA_FILTER_PERIOD, MA_BUFFER_PCT, MA_SHORT, MA_MID,
    ROTATION_THRESHOLD, MAX_PER_SECTOR, SECTOR_MAP, MIN_CASH_RESERVE,
    CASH_ETF_TICKER, CASH_ETF_NAME
)
from data import get_ranked_stocks
from earnings import filter_earnings_risk


def select_targets(current_holdings: list[str] = None) -> list[str]:
    """
    升级版选股逻辑：
    1. 风险调整动量（涨幅 / 年化波动率）
    2. 200日均线 + 3%缓冲区 + 双均线确认（5日>20日）
    3. 行业集中度限制（每子行业最多2只）
    4. 持仓宽容度（动量差<2%不换仓，节省FX成本）
    """
    if current_holdings is None:
        current_holdings = []

    signals = get_ranked_stocks()

    if signals.empty:
        print("警告：无有效数据，本周保持空仓")
        return []

    qualified = signals[signals["above_ma"] == True].copy()

    if qualified.empty:
        print(f"警告：所有股票均低于200日均线（含3%缓冲区）")
        print(f"空仓策略：转入 {CASH_ETF_NAME} 收取无风险利息（约3.5-4%/年）")
        return [CASH_ETF_TICKER]   # 空仓期持有货币市场ETF

    # 行业集中度过滤：每个子行业最多 MAX_PER_SECTOR 只
    selected = []
    sector_count: dict[str, int] = {}
    for _, row in qualified.iterrows():
        ticker = row["ticker"]
        sector = SECTOR_MAP.get(ticker, "other")
        if sector_count.get(sector, 0) >= MAX_PER_SECTOR:
            continue
        selected.append(row)
        sector_count[sector] = sector_count.get(sector, 0) + 1
        if len(selected) >= MAX_POSITIONS:
            break

    if not selected:
        return []

    new_targets = [r["ticker"] for r in selected]
    score_map = dict(zip(signals["ticker"], signals["vol_adj_momentum"]))

    # 持仓宽容度：新标的动量领先不足2%则保留旧持仓（降低FX损耗）
    if current_holdings:
        final_targets = list(new_targets)
        for i, ticker in enumerate(new_targets):
            if ticker in current_holdings:
                continue
            replaced = next((h for h in current_holdings if h not in new_targets), None)
            if replaced and replaced in score_map:
                new_score = score_map.get(ticker, 0)
                old_score = score_map.get(replaced, 0)
                if old_score > 0 and (new_score - old_score) / abs(old_score) < ROTATION_THRESHOLD:
                    final_targets[i] = replaced
                    print(f"  宽容度保留 {replaced}（新标的 {ticker} 动量仅领先 "
                          f"{(new_score-old_score)/abs(old_score)*100:.1f}% < 2%，不换仓节省FX）")
        new_targets = final_targets[:MAX_POSITIONS]

    # 打印结果
    print("\n=== 本周选股结果 ===")
    print(f"{'排名':<4} {'股票':<8} {'风险调整动量':<14} {'价格':<10} {'均线':<10} {'行业'}")
    print("-" * 60)
    for i, ticker in enumerate(new_targets):
        row_list = signals[signals["ticker"] == ticker]
        if row_list.empty:
            continue
        row = row_list.iloc[0]
        sector = SECTOR_MAP.get(ticker, "other")
        flag = " ★" if ticker == "MU" else ""
        print(f"{i+1:<4} {ticker:<8} {row['vol_adj_momentum']:<14.2f} "
              f"{row['price']:<10.2f} {row['ma200']:<10.2f} {sector}{flag}")

    # 财报风险过滤：有财报的股票顺延替换
    fallback = [t for t in signals["ticker"].tolist() if t not in new_targets]
    new_targets = filter_earnings_risk(new_targets, fallback)

    return new_targets


def check_stop_loss(positions: list[dict], prices: dict[str, float]) -> list[str]:
    to_sell = []
    for pos in positions:
        ticker = pos.get("ticker")
        avg_price = pos.get("averagePrice", 0)
        current = prices.get(ticker, 0)
        if avg_price > 0 and current > 0:
            pnl_pct = (current - avg_price) / avg_price
            if pnl_pct < -STOP_LOSS_PCT:
                print(f"止损触发: {ticker} 亏损 {pnl_pct:.1%}，成本 {avg_price:.2f}，现价 {current:.2f}")
                to_sell.append(ticker)
    return to_sell


def compute_allocation(targets: list[str], total_cash: float,
                       min_reserve: float = MIN_CASH_RESERVE) -> dict[str, float]:
    investable = total_cash - min_reserve
    if investable <= 0 or not targets:
        return {}
    per_stock = investable / len(targets)
    return {t: round(per_stock, 2) for t in targets}
