import os
import time
import pickle
import requests
import numpy as np
from pathlib import Path
import pandas as pd
from datetime import datetime, timedelta
from dotenv import load_dotenv
from config import UNIVERSE, MOMENTUM_PERIOD, MA_FILTER_PERIOD, MA_BUFFER_PCT, MA_SHORT, MA_MID

load_dotenv()
TWELVE_DATA_KEY = os.getenv("TWELVE_DATA_KEY", "")

CACHE_FILE = Path(__file__).parent / "logs" / "price_cache.pkl"
CACHE_TTL_HOURS = 6

YF_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "application/json",
}

# Twelve Data 的欧洲/OTC 股票映射表
# 对于无法识别的 ticker，尝试加交易所后缀
TWELVE_DATA_EXCHANGE_MAP = {
    "ASML":  "ASML:NASDAQ",   # ASML 在纳斯达克也有ADR
    "SAP":   "SAP:NYSE",      # SAP 在纽交所有ADR
    "LVMUY": "LVMUY:OTC",
    "SIEGY": "SIEGY:OTC",
    "XEON":  None,            # Twelve Data 不支持，直接用 Yahoo Finance
}


def _load_cache() -> pd.DataFrame | None:
    if not CACHE_FILE.exists():
        return None
    age = (datetime.now() - datetime.fromtimestamp(CACHE_FILE.stat().st_mtime)).total_seconds()
    if age > CACHE_TTL_HOURS * 3600:
        return None
    try:
        with open(CACHE_FILE, "rb") as f:
            print("使用本地缓存数据（6小时内）")
            return pickle.load(f)
    except Exception:
        return None


def _save_cache(df: pd.DataFrame):
    CACHE_FILE.parent.mkdir(exist_ok=True)
    with open(CACHE_FILE, "wb") as f:
        pickle.dump(df, f)


# ─────────────────────────────────────────────
#  Twelve Data 数据源
# ─────────────────────────────────────────────
def _fetch_twelve_data(ticker: str, days: int = 500) -> pd.Series | None:
    """Twelve Data API 获取日K数据（官方API，更稳定）"""
    if not TWELVE_DATA_KEY:
        return None
    # 部分ticker不支持，直接跳过
    if TWELVE_DATA_EXCHANGE_MAP.get(ticker) is None and ticker in TWELVE_DATA_EXCHANGE_MAP:
        return None

    symbol = TWELVE_DATA_EXCHANGE_MAP.get(ticker, ticker)
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": symbol,
        "interval": "1day",
        "start_date": start_date,
        "outputsize": days,
        "apikey": TWELVE_DATA_KEY,
        "format": "JSON",
    }
    try:
        r = requests.get(url, params=params, timeout=15)
        if r.status_code != 200:
            return None
        data = r.json()
        if data.get("status") == "error" or "values" not in data:
            return None
        values = data["values"]
        if not values:
            return None
        dates = pd.to_datetime([v["datetime"] for v in values])
        closes = [float(v["close"]) for v in values]
        s = pd.Series(closes, index=dates, name=ticker, dtype=float)
        s = s.sort_index()   # Twelve Data 返回倒序，需要正序
        return s if len(s) > 50 else None
    except Exception:
        return None


# ─────────────────────────────────────────────
#  Yahoo Finance 备用数据源
# ─────────────────────────────────────────────
def _fetch_yahoo(ticker: str, days: int = 500) -> pd.Series | None:
    """直接请求 Yahoo Finance API（备用）"""
    # XEON 在 Yahoo Finance 上叫 XEON.DE
    yf_ticker = "XEON.DE" if ticker == "XEON" else ticker
    end = int(datetime.now().timestamp())
    start = int((datetime.now() - timedelta(days=days)).timestamp())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{yf_ticker}"
           f"?interval=1d&period1={start}&period2={end}")
    try:
        r = requests.get(url, headers=YF_HEADERS, timeout=10)
        if r.status_code != 200:
            return None
        result = r.json()["chart"]["result"]
        if not result:
            return None
        timestamps = result[0]["timestamp"]
        closes = result[0]["indicators"]["quote"][0]["close"]
        dates = pd.to_datetime(timestamps, unit="s", utc=True).tz_convert("America/New_York").normalize()
        s = pd.Series(closes, index=dates, name=ticker, dtype=float).dropna()
        return s if len(s) > 50 else None
    except Exception:
        return None


# ─────────────────────────────────────────────
#  统一入口：主 Twelve Data，备用 Yahoo
# ─────────────────────────────────────────────
def _fetch_single(ticker: str, days: int = 500) -> pd.Series | None:
    # 优先 Twelve Data
    if TWELVE_DATA_KEY:
        s = _fetch_twelve_data(ticker, days)
        if s is not None:
            return s
        # Twelve Data 失败，降级到 Yahoo Finance
        print(f"  [{ticker}] Twelve Data 无数据，切换到 Yahoo Finance...")

    # Yahoo Finance 备用
    return _fetch_yahoo(ticker, days)


def fetch_prices(tickers: list[str]) -> pd.DataFrame:
    source = "Twelve Data + Yahoo Finance 备用" if TWELVE_DATA_KEY else "Yahoo Finance"
    print(f"数据源: {source}")
    all_series = []
    failed = []
    for ticker in tickers:
        s = _fetch_single(ticker)
        if s is not None:
            all_series.append(s)
        else:
            failed.append(ticker)
        time.sleep(0.3)   # 避免触发限速
    if failed:
        print(f"以下股票数据获取失败，已跳过: {failed}")
    if not all_series:
        raise RuntimeError("所有股票数据获取失败，请检查网络")
    return pd.concat(all_series, axis=1).dropna(how="all")


def compute_signals(prices: pd.DataFrame) -> pd.DataFrame:
    """
    风险调整动量 + 200日均线缓冲区 + 双均线确认
    """
    empty_cols = ["ticker", "momentum", "vol_adj_momentum", "above_ma", "price", "ma200"]
    if prices.empty:
        return pd.DataFrame(columns=empty_cols)

    results = []
    min_len = MA_FILTER_PERIOD + MOMENTUM_PERIOD + 5

    for ticker in prices.columns:
        s = prices[ticker].dropna()
        if len(s) < min_len:
            continue

        latest_price = float(s.iloc[-1])
        ma200 = float(s.tail(MA_FILTER_PERIOD).mean())
        ma_short = float(s.tail(MA_SHORT).mean())
        ma_mid = float(s.tail(MA_MID).mean())

        raw_momentum = (float(s.iloc[-6]) / float(s.iloc[-(MOMENTUM_PERIOD + 5)]) - 1) * 100

        daily_returns = s.pct_change().dropna()
        vol_90 = float(daily_returns.tail(MOMENTUM_PERIOD).std()) * np.sqrt(252) * 100
        vol_adj_momentum = raw_momentum / vol_90 if vol_90 > 0 else 0

        # 3%缓冲区 + 5日>20日双均线确认
        above_ma = (latest_price > ma200 * (1 - MA_BUFFER_PCT)) and (ma_short > ma_mid)

        results.append({
            "ticker": ticker,
            "momentum": round(raw_momentum, 2),
            "vol_adj_momentum": round(vol_adj_momentum, 3),
            "above_ma": above_ma,
            "price": round(latest_price, 4),
            "ma200": round(ma200, 4),
            "ma5": round(ma_short, 4),
            "ma20": round(ma_mid, 4),
        })

    if not results:
        return pd.DataFrame(columns=empty_cols)

    return (pd.DataFrame(results)
            .sort_values("vol_adj_momentum", ascending=False)
            .reset_index(drop=True))


def get_eurusd_rate() -> float:
    """获取当前 EUR/USD 汇率（1 EUR = ? USD）"""
    s = _fetch_yahoo("EURUSD=X", days=5)
    if s is not None and not s.empty:
        rate = float(s.iloc[-1])
        print(f"EUR/USD 汇率: {rate:.4f}")
        return rate
    print("EUR/USD 汇率获取失败，使用默认值 1.10")
    return 1.10


def get_current_price(yf_ticker: str) -> float | None:
    """获取单个 ticker 的最新收盘价（优先用缓存，避免重复请求）"""
    # 先尝试从缓存拿（选股刚下载过，直接复用）
    cached = _load_cache()
    if cached is not None and yf_ticker in cached.columns:
        s = cached[yf_ticker].dropna()
        if not s.empty:
            return float(s.iloc[-1])
    # 缓存没有再单独请求
    s = _fetch_yahoo(yf_ticker, days=5)
    if s is not None and not s.empty:
        return float(s.iloc[-1])
    return None


def get_latest_prices(tickers: list[str]) -> dict[str, float]:
    """从缓存批量获取最新价格（用于下单计算股数）"""
    cached = _load_cache()
    prices = {}
    for ticker in tickers:
        if cached is not None and ticker in cached.columns:
            s = cached[ticker].dropna()
            if not s.empty:
                prices[ticker] = float(s.iloc[-1])
    return prices


def get_ranked_stocks() -> pd.DataFrame:
    cached = _load_cache()
    if cached is not None:
        return compute_signals(cached)
    print(f"正在获取 {len(UNIVERSE)} 只股票的行情数据...")
    prices = fetch_prices(UNIVERSE)
    _save_cache(prices)
    return compute_signals(prices)
