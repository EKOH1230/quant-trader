"""
报表模块 — 专业分析师格式
- 每次交易后自动更新 PORTFOLIO_REPORT.md（持久化主报表）
- 同时存档带时间戳的快照
"""
import json
from datetime import datetime, timedelta
from pathlib import Path
from broker import Trading212
from ledger import _load as load_ledger
from config import T212_TICKER_MAP, STOP_LOSS_PCT

_ROOT         = Path(__file__).parent
REPORTS_DIR   = _ROOT / "logs" / "reports"
LIVE_REPORT   = _ROOT / "PORTFOLIO_REPORT.md"    # Markdown 备份
LIVE_HTML     = _ROOT / "PORTFOLIO_REPORT.html"  # 主报表（浏览器打开）

# T212 ticker → 策略代码（反向映射，用于显示）
T212_TO_STRATEGY = {v: k for k, v in T212_TICKER_MAP.items()}

# 显示用货币（native currency of T212 instrument）
T212_CURRENCY = {
    "ENRd_EQ":  "EUR",
    "DBXTd_EQ": "EUR",
}

SECTOR_NAMES = {
    "tech_mega":    "Tech Mega-Cap",
    "semiconductor":"Semiconductor",
    "enterprise_sw":"Enterprise SW",
    "luxury":       "Luxury",
    "industrial":   "Industrial",
    "etf":          "ETF",
    "other":        "Other",
}

SECTOR_MAP = {
    "AAPL": "tech_mega", "MSFT": "tech_mega", "GOOGL": "tech_mega",
    "META": "tech_mega", "AMZN": "tech_mega",
    "NVDA": "semiconductor", "MU": "semiconductor", "AMD": "semiconductor",
    "TSM": "semiconductor", "AVGO": "semiconductor",
    "AMAT": "semiconductor", "LRCX": "semiconductor", "ASML": "semiconductor",
    "SAP": "enterprise_sw",
    "LVMUY": "luxury", "SIEGY": "industrial",
}


def _currency(t212_ticker: str) -> str:
    return T212_CURRENCY.get(t212_ticker, "USD")


def _sep(char="─", width=68) -> str:
    return char * width


def _pct(val: float, decimals=2) -> str:
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.{decimals}f}%"


def _eur(val: float, plus=False) -> str:
    sign = "+" if plus and val >= 0 else ""
    return f"{sign}€{val:.2f}"


def generate_analyst_report(trades: list[dict] = None,
                             signals_df=None,
                             week_num: int = None) -> str:
    """
    生成专业分析师格式报告（Markdown），同时更新主报表和存档快照。
    trades: [{"action":"buy/sell", "ticker":"MU", "amount":10.0,
              "t212_ticker":"MU_US_EQ", "quantity":0.02, "price":789.0}]
    """
    if trades is None:
        trades = []

    now     = datetime.now()
    week    = week_num or int(now.strftime("%W"))
    broker  = Trading212()
    summary = broker.get_account_summary()
    all_pos = broker.get_positions()
    ledger  = load_ledger()

    # 量化持仓（quant_positions.json 存策略代码如 "MU"，T212 返回 "MU_US_EQ"，需映射）
    qf_path = _ROOT / "logs" / "quant_positions.json"
    quant_held_strategy = json.loads(qf_path.read_text()) if qf_path.exists() else []
    # 策略代码 → T212代码
    quant_held_t212 = {T212_TICKER_MAP.get(t, t) for t in quant_held_strategy}
    quant_pos       = [p for p in all_pos if p["ticker"] in quant_held_t212]

    # 量化投资组合价值
    initial_capital = 50.0
    quant_mkt_val   = sum(p["currentPrice"] * p["quantity"] for p in quant_pos)
    quant_cost      = sum(p["averagePrice"]  * p["quantity"] for p in quant_pos)
    quant_ppl       = quant_mkt_val - quant_cost
    quant_cash      = ledger.get("quant_cash", 0)
    quant_total     = quant_mkt_val + quant_cash
    total_return    = (quant_total / initial_capital - 1) * 100

    # ── 组装 Markdown ─────────────────────────────────────────────────
    L = []

    def line(s=""): L.append(s)

    # ── HEADER ────────────────────────────────────────────────────────
    line("# QUANT MOMENTUM PORTFOLIO — TRADE REPORT")
    line()
    line(f"| | |")
    line(f"|---|---|")
    line(f"| **Date** | {now.strftime('%Y-%m-%d %H:%M CET')} |")
    line(f"| **Week** | W{week:02d} / {now.year} |")
    line(f"| **Strategy** | Weekly Momentum Rotation — Dual MA Filter |")
    line(f"| **Account** | Trading212 LIVE |")
    line(f"| **Universe** | 16 stocks · US Tech + Semiconductors + EU |")
    line()

    # ── EXECUTIVE SUMMARY ─────────────────────────────────────────────
    line("## Executive Summary")
    line()
    deployed_pct = (quant_cost / initial_capital * 100) if initial_capital else 0
    line(f"| Metric | Value |")
    line(f"|--------|-------|")
    line(f"| Initial Capital | €{initial_capital:.2f} |")
    line(f"| Deployed | {_eur(quant_cost)} ({deployed_pct:.0f}%) |")
    line(f"| Cash Reserve | {_eur(quant_cash)} |")
    line(f"| Portfolio Market Value | {_eur(quant_total)} |")
    line(f"| Unrealised P&L | {_eur(quant_ppl, plus=True)} ({_pct((quant_ppl/quant_cost*100) if quant_cost else 0)}) |")
    line(f"| Cumulative Return | {_pct(total_return)} (vs initial €{initial_capital:.0f}) |")
    line(f"| Open Positions | {len(quant_pos)} / 5 |")
    line()

    # ── THIS WEEK'S TRADES ────────────────────────────────────────────
    if trades:
        line("## Trade Activity")
        line()
        buys  = [t for t in trades if t.get("action") == "buy"]
        sells = [t for t in trades if t.get("action") == "sell"]

        if buys:
            line("### Buys")
            line()
            line("| # | Ticker | Sector | Allocated | Shares | Entry Price | Stop Loss |")
            line("|---|--------|--------|-----------|--------|-------------|-----------|")
            for i, t in enumerate(buys, 1):
                strat_t  = t.get("ticker", "")
                t212_t   = t.get("t212_ticker", T212_TICKER_MAP.get(strat_t, strat_t))
                cur      = _currency(t212_t)
                price    = t.get("price", 0)
                qty      = t.get("quantity", 0)
                stop     = price * (1 - STOP_LOSS_PCT) if price else 0
                sector   = SECTOR_NAMES.get(SECTOR_MAP.get(strat_t, "other"), "Other")
                amt      = t.get("amount", 0)
                line(f"| {i} | **{strat_t}** | {sector} | {_eur(amt)} | {qty:.4f} | "
                     f"{cur} {price:.2f} | {cur} {stop:.2f} |")
            line()

        if sells:
            line("### Sells")
            line()
            line("| # | Ticker | Proceeds | Reason |")
            line("|---|--------|----------|--------|")
            for i, t in enumerate(sells, 1):
                line(f"| {i} | **{t.get('ticker','')}** | "
                     f"{_eur(t.get('amount',0))} | {t.get('reason','-')} |")
            line()

    # ── PORTFOLIO POSITIONS ───────────────────────────────────────────
    line("## Portfolio Positions")
    line()
    if not quant_pos:
        line("> **CASH** — No open positions. All candidates below 200-day MA.")
        line("> Strategy: Parked in XEON EUR Overnight Rate ETF (~3.5–4% p.a.)")
    else:
        line("| Ticker | Strategy | Sector | Shares | Avg Entry | Current | "
             "Mkt Value | Unreal. P&L | Stop Loss | Status |")
        line("|--------|----------|--------|--------|-----------|---------|"
             "-----------|-------------|-----------|--------|")
        for p in quant_pos:
            t212_t   = p["ticker"]
            strat_t  = T212_TO_STRATEGY.get(t212_t, t212_t)
            cur      = _currency(t212_t)
            avg      = p["averagePrice"]
            curr_p   = p["currentPrice"]
            qty      = p["quantity"]
            mkt_val  = curr_p * qty
            ppl      = p.get("ppl") or (mkt_val - avg * qty)
            stop     = avg * (1 - STOP_LOSS_PCT)
            ret_pct  = (curr_p / avg - 1) * 100 if avg else 0
            sector   = SECTOR_NAMES.get(SECTOR_MAP.get(strat_t, "other"), "Other")
            status   = "🟢 HOLD" if ret_pct > -2 else ("🟡 WATCH" if ret_pct > -STOP_LOSS_PCT*100 else "🔴 STOP")
            line(f"| **{strat_t}** | `{t212_t}` | {sector} | {qty:.4f} | "
                 f"{cur} {avg:.2f} | {cur} {curr_p:.2f} | "
                 f"{_eur(mkt_val)} | {_eur(ppl, plus=True)} ({_pct(ret_pct)}) | "
                 f"{cur} {stop:.2f} | {status} |")
    line()

    # ── SIGNAL SCORECARD ─────────────────────────────────────────────
    if signals_df is not None and not signals_df.empty:
        line("## Signal Scorecard")
        line()
        line("> Ranking: Vol-Adj Momentum = 90-day return ÷ annualised volatility")
        line()
        line("| Rank | Ticker | Sector | Vol-Adj Mom | Price | MA200 | MA5 > MA20 | Selected |")
        line("|------|--------|--------|-------------|-------|-------|------------|----------|")
        selected_tickers = [t.get("ticker") for t in trades if t.get("action") == "buy"]
        for i, row in signals_df.iterrows():
            rank     = int(i) + 1
            tick     = row["ticker"]
            sector   = SECTOR_NAMES.get(SECTOR_MAP.get(tick, "other"), "Other")
            above    = "✅" if row.get("above_ma") else "❌"
            sel      = "✅ **IN**" if tick in selected_tickers else ("❌ Below MA" if not row.get("above_ma") else "— Ranked out")
            ma5      = row.get("ma5", 0)
            ma20     = row.get("ma20", 0)
            dual_ma  = "✅" if ma5 > ma20 else "❌"
            line(f"| {rank} | **{tick}** | {sector} | {row['vol_adj_momentum']:.3f} | "
                 f"{row['price']:.2f} | {row['ma200']:.2f} | {dual_ma} | {sel} |")
        line()

    # ── RISK DASHBOARD ────────────────────────────────────────────────
    line("## Risk Dashboard")
    line()
    line("| Parameter | Value | Note |")
    line("|-----------|-------|------|")
    line(f"| Stop Loss Trigger | -{STOP_LOSS_PCT*100:.0f}% from avg entry | Per-position, checked weekly |")
    line(f"| Capital at Risk | {_eur(quant_cost * STOP_LOSS_PCT)} | Max loss if all stops hit |")
    line(f"| Concentration (top sector) | Semiconductor: {sum(1 for p in quant_pos if SECTOR_MAP.get(T212_TO_STRATEGY.get(p['ticker'],''),'') == 'semiconductor')} / {len(quant_pos)} | Max 2 per sector enforced |")
    line(f"| Backtest Max Drawdown | -23.7% | 2022–2026, incl. bear market |")
    line(f"| Backtest Sharpe | 1.68 | Weekly rebalancing, 2022–2026 |")
    line(f"| Backtest vs SPY | +121.9% alpha | 2022–2026 |")
    line()

    # ── POSITION STOP LEVELS ─────────────────────────────────────────
    if quant_pos:
        line("## Stop Loss Levels")
        line()
        line("| Ticker | Entry | Stop (-8%) | Distance | Action if Triggered |")
        line("|--------|-------|------------|----------|---------------------|")
        for p in quant_pos:
            t212_t  = p["ticker"]
            strat_t = T212_TO_STRATEGY.get(t212_t, t212_t)
            cur     = _currency(t212_t)
            avg     = p["averagePrice"]
            curr_p  = p["currentPrice"]
            stop    = avg * (1 - STOP_LOSS_PCT)
            dist    = (curr_p / stop - 1) * 100
            action  = "SELL ALL — Market order" if curr_p <= stop else "Monitor"
            line(f"| **{strat_t}** | {cur} {avg:.2f} | {cur} {stop:.2f} | "
                 f"{_pct(dist)} above stop | {action} |")
        line()

    # ── NEXT ACTIONS ─────────────────────────────────────────────────
    next_monday = now + timedelta(days=(7 - now.weekday()) % 7 or 7)
    line("## Next Actions")
    line()
    line(f"| | |")
    line(f"|---|---|")
    line(f"| **Next Rebalance** | {next_monday.strftime('%Y-%m-%d')} (Monday) 16:30 CET |")
    line(f"| **Weekly Report** | {(next_monday - timedelta(days=2)).strftime('%Y-%m-%d')} (Friday) 22:30 CET |")
    line(f"| **Rotation Trigger** | New momentum score > 2% above current holdings |")
    line(f"| **Stop Loss Check** | Weekly at rebalance + live monitoring |")
    line(f"| **Cash Sweep** | XEON (DBXTd_EQ) if all stocks below 200-day MA |")
    line()

    # ── AUDIT TRAIL ──────────────────────────────────────────────────
    line("## Audit Trail")
    line()
    log = ledger.get("log", [])
    recent = sorted(log, key=lambda x: x["time"], reverse=True)[:10]
    line("| Time | Type | Ticker | Amount |")
    line("|------|------|--------|--------|")
    for entry in recent:
        t    = entry["time"][:16].replace("T", " ")
        typ  = entry["type"].upper()
        tick = entry.get("ticker", "—")
        amt  = entry.get("amount", 0)
        line(f"| {t} | {typ} | {tick} | {_eur(abs(amt), plus=(amt>=0))} |")
    line()

    # ── FOOTER ───────────────────────────────────────────────────────
    line("---")
    line(f"*Generated {now.strftime('%Y-%m-%d %H:%M')} · Strategy: Dual-MA Momentum Rotation · "
         f"Universe: 16 stocks · Broker: Trading212 LIVE*")

    report = "\n".join(L)

    # 保存 Markdown 备份
    LIVE_REPORT.write_text(report, encoding="utf-8")

    # 生成 HTML（主报表，双击浏览器打开）
    html = _md_to_html(report, now)
    LIVE_HTML.write_text(html, encoding="utf-8")

    # 存档快照
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    snapshot_md   = REPORTS_DIR / f"report_{now.strftime('%Y%m%d_%H%M')}.md"
    snapshot_html = REPORTS_DIR / f"report_{now.strftime('%Y%m%d_%H%M')}.html"
    snapshot_md.write_text(report, encoding="utf-8")
    snapshot_html.write_text(html, encoding="utf-8")

    print(f"\n主报表已更新: {LIVE_HTML}  (双击用浏览器打开)")
    return report


def _md_to_html(md: str, now: datetime) -> str:
    """将 Markdown 转为带样式的 HTML，无需任何第三方库"""
    import re

    # 转义 HTML 特殊字符（先做，避免后面处理出错）
    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    lines = md.split("\n")
    html_lines = []
    in_table = False

    for raw in lines:
        line = raw

        # ── 标题 ──────────────────────────────────────────────
        if line.startswith("### "):
            html_lines.append(f"<h3>{esc(line[4:])}</h3>")
            continue
        if line.startswith("## "):
            if in_table:
                html_lines.append("</table>"); in_table = False
            html_lines.append(f"<h2>{esc(line[3:])}</h2>")
            continue
        if line.startswith("# "):
            html_lines.append(f"<h1>{esc(line[2:])}</h1>")
            continue

        # ── 表格行 ────────────────────────────────────────────
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            # 分隔行（|---|---|）跳过
            if all(re.match(r"^[-: ]+$", c) for c in cells):
                continue
            if not in_table:
                html_lines.append('<table>')
                in_table = True
                tag = "th"
            else:
                tag = "td"
            row_html = "".join(
                f"<{tag}>{_inline(c)}</{tag}>" for c in cells
            )
            html_lines.append(f"<tr>{row_html}</tr>")
            continue

        # 表格结束
        if in_table:
            html_lines.append("</table>")
            in_table = False

        # ── 引用块 ────────────────────────────────────────────
        if line.startswith("> "):
            html_lines.append(f"<blockquote>{_inline(line[2:])}</blockquote>")
            continue

        # ── 水平线 ────────────────────────────────────────────
        if line.startswith("---"):
            html_lines.append("<hr>")
            continue

        # ── 斜体说明（*...* 单行）────────────────────────────
        if line.startswith("*") and line.endswith("*"):
            html_lines.append(f"<p class='footer'>{_inline(line)}</p>")
            continue

        # ── 普通段落 ──────────────────────────────────────────
        if line.strip():
            html_lines.append(f"<p>{_inline(line)}</p>")
        else:
            html_lines.append("<br>")

    if in_table:
        html_lines.append("</table>")

    body = "\n".join(html_lines)

    return f"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Quant Portfolio Report — {now.strftime('%Y-%m-%d')}</title>
<style>
  body {{ font-family: 'Segoe UI', Arial, sans-serif; background: #0f1117;
          color: #e0e0e0; max-width: 1100px; margin: 40px auto; padding: 0 24px; }}
  h1   {{ color: #00d4ff; border-bottom: 2px solid #00d4ff; padding-bottom: 8px;
          font-size: 1.6em; letter-spacing: 1px; }}
  h2   {{ color: #7ecfff; border-left: 4px solid #00d4ff; padding-left: 12px;
          margin-top: 36px; font-size: 1.2em; }}
  h3   {{ color: #a0c8ff; font-size: 1.05em; margin-top: 20px; }}
  table {{ border-collapse: collapse; width: 100%; margin: 12px 0 20px 0;
           font-size: 0.9em; }}
  th   {{ background: #1a2340; color: #7ecfff; padding: 9px 14px;
          text-align: left; border-bottom: 2px solid #00d4ff; }}
  td   {{ padding: 8px 14px; border-bottom: 1px solid #222b3d; }}
  tr:hover td {{ background: #141c2e; }}
  blockquote {{ background: #1a2340; border-left: 4px solid #f0a500;
                margin: 0; padding: 10px 16px; color: #f0c070;
                border-radius: 0 6px 6px 0; }}
  code {{ background: #1e2a3a; color: #79c0ff; padding: 2px 6px;
          border-radius: 4px; font-size: 0.85em; }}
  strong {{ color: #ffffff; }}
  em   {{ color: #a8c0d0; }}
  hr   {{ border: none; border-top: 1px solid #2a3a50; margin: 28px 0; }}
  p.footer {{ color: #556070; font-size: 0.82em; font-style: italic; }}
  p    {{ margin: 4px 0; line-height: 1.6; }}
  /* 状态颜色 */
  td:contains("HOLD") {{ color: #3fb950; }}
</style>
</head>
<body>
{body}
</body>
</html>"""


def _inline(text: str) -> str:
    """处理行内格式：**bold**、`code`、*italic*"""
    import re
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'`(.+?)`',       r'<code>\1</code>',     text)
    text = re.sub(r'\*(.+?)\*',     r'<em>\1</em>',         text)
    # 状态标签颜色
    text = text.replace("🟢 HOLD",  '<span style="color:#3fb950">🟢 HOLD</span>')
    text = text.replace("🟡 WATCH", '<span style="color:#d29922">🟡 WATCH</span>')
    text = text.replace("🔴 STOP",  '<span style="color:#f85149">🔴 STOP</span>')
    text = text.replace("✅",       '<span style="color:#3fb950">✅</span>')
    text = text.replace("❌",       '<span style="color:#f85149">❌</span>')
    return text


# ── 旧接口兼容（run.py 调用）────────────────────────────────────────
def generate_trade_report(trades: list[dict], signals_df=None) -> str:
    """run.py 调用入口 — 转发到新的专业格式报告"""
    return generate_analyst_report(trades=trades, signals_df=signals_df)


def generate_weekly_report() -> str:
    """周报 — 同样用专业格式"""
    return generate_analyst_report(trades=[])


if __name__ == "__main__":
    import sys
    print(generate_analyst_report(trades=[]))
