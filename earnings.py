"""
财报风险过滤模块
每周一执行前检查选出的股票本周是否有财报
有财报 → 跳过该股，顺延选下一名
"""
import requests
import time
from datetime import datetime, timedelta

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "application/json",
}


def get_next_earnings_date(ticker: str) -> datetime | None:
    """查询 Yahoo Finance 获取该股票的下次财报日期"""
    url = (f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{ticker}"
           f"?modules=calendarEvents")
    try:
        r = requests.get(url, headers=HEADERS, timeout=10)
        if r.status_code != 200:
            return None
        data = r.json()
        earnings = (data.get("quoteSummary", {})
                       .get("result", [{}])[0]
                       .get("calendarEvents", {})
                       .get("earnings", {}))
        dates = earnings.get("earningsDate", [])
        if not dates:
            return None
        # 取最近一个财报日（可能是区间，取第一个）
        ts = dates[0].get("raw")
        if ts:
            return datetime.fromtimestamp(ts)
    except Exception:
        return None
    return None


def has_earnings_this_week(ticker: str, today: datetime = None) -> tuple[bool, str]:
    """
    判断该股票本周（今天到下周日）是否有财报
    返回 (有财报, 财报日期字符串)
    """
    if today is None:
        today = datetime.now()
    week_end = today + timedelta(days=7)

    date = get_next_earnings_date(ticker)
    if date is None:
        return False, "无法获取"
    if today <= date <= week_end:
        return True, date.strftime("%m/%d")
    return False, date.strftime("%m/%d")


def filter_earnings_risk(targets: list[str], fallback_pool: list[str]) -> list[str]:
    """
    主入口：检查目标列表中每只股票的财报风险
    有财报 → 从 fallback_pool 顺延补位

    targets:       策略选出的5只股票
    fallback_pool: 按动量排名的完整列表（用于补位）
    """
    print("\n=== 财报风险检查 ===")
    today = datetime.now()
    final = []
    skipped = []

    for ticker in targets:
        has_earn, earn_date = has_earnings_this_week(ticker, today)
        if has_earn:
            print(f"  [!] {ticker} 本周有财报 ({earn_date})，跳过 -> 寻找替补")
            skipped.append(ticker)
        else:
            status = f"财报日: {earn_date}" if earn_date != "无法获取" else "无近期财报"
            print(f"  [OK] {ticker} 安全  ({status})")
            final.append(ticker)
        time.sleep(0.3)

    # 从 fallback_pool 里按顺序补位
    for ticker in fallback_pool:
        if len(final) >= len(targets):
            break
        if ticker in final or ticker in targets:
            continue
        has_earn, earn_date = has_earnings_this_week(ticker, today)
        if not has_earn:
            print(f"  [+] 补位: {ticker} (财报日: {earn_date})")
            final.append(ticker)
        time.sleep(0.3)

    if skipped:
        print(f"  本周跳过（财报风险）: {skipped}")

    return final
