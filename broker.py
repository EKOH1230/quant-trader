import base64
import requests
import time
from config import T212_KEY_ID, T212_SECRET, T212_BASE_URL, T212_MODE, T212_TICKER_MAP, T212_EUR_INSTRUMENTS


class Trading212:
    """Trading212 REST API 封装"""

    def __init__(self):
        if not T212_KEY_ID or not T212_SECRET:
            raise ValueError("未设置 T212_KEY_ID 或 T212_SECRET，请检查 .env 文件")
        credentials = base64.b64encode(f"{T212_KEY_ID}:{T212_SECRET}".encode()).decode()
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/json",
        })
        self.base = T212_BASE_URL
        print(f"Trading212 已连接 [{T212_MODE.upper()} 模式] → {self.base}")

    def _get(self, path: str, params: dict = None) -> dict:
        url = f"{self.base}{path}"
        resp = self.session.get(url, params=params, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def _post(self, path: str, body: dict) -> dict:
        url = f"{self.base}{path}"
        resp = self.session.post(url, json=body, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def _delete(self, path: str) -> None:
        url = f"{self.base}{path}"
        resp = self.session.delete(url, timeout=15)
        resp.raise_for_status()

    # ── 账户 ────────────────────────────────────────────────
    def get_account_summary(self) -> dict:
        """获取账户资金概况"""
        return self._get("/api/v0/equity/account/cash")

    def get_free_cash(self) -> float:
        """返回可用现金（EUR）"""
        data = self.get_account_summary()
        return float(data.get("free", 0))

    # ── 持仓 ────────────────────────────────────────────────
    def get_positions(self) -> list[dict]:
        """获取当前所有持仓"""
        data = self._get("/api/v0/equity/portfolio")
        return data if isinstance(data, list) else data.get("items", [])

    def get_position(self, ticker: str) -> dict | None:
        """获取单只股票持仓，不存在返回 None"""
        try:
            return self._get(f"/api/v0/equity/portfolio/{ticker}")
        except requests.HTTPError as e:
            if e.response.status_code == 404:
                return None
            raise

    def _t212_ticker(self, ticker: str) -> str:
        """将策略代码转换为 T212 实际 instrument 代码"""
        return T212_TICKER_MAP.get(ticker, ticker)

    # ── 订单 ────────────────────────────────────────────────
    def place_market_buy(self, ticker: str, amount_eur: float,
                          price: float = None, eurusd: float = 1.10) -> dict:
        """
        按金额买入（T212 只支持按股数下单）
        - price: Yahoo Finance 最新收盘价（本地货币）
        - eurusd: EUR/USD 汇率（USD计价股用，EUR计价传1.0）
        """
        t212_ticker = self._t212_ticker(ticker)

        if price is None or price <= 0:
            raise ValueError(f"无法获取 {ticker} 价格，跳过下单")

        # EUR计价instrument直接用EUR价格，USD计价股需汇率换算
        if ticker in T212_EUR_INSTRUMENTS:
            quantity = amount_eur / price
        else:
            quantity = (amount_eur * eurusd) / price

        quantity = round(quantity, 4)   # T212 最多支持4位小数
        if quantity <= 0:
            raise ValueError(f"{ticker} 计算股数为0")

        body = {"ticker": t212_ticker, "quantity": quantity}
        result = self._post("/api/v0/equity/orders/market", body)
        print(f"  买入 {ticker} ({t212_ticker}): {amount_eur:.2f} EUR "
              f"= {quantity} 股 @ {price:.2f} → 订单ID {result.get('id')}")
        return result

    def place_market_sell_all(self, ticker: str) -> dict | None:
        """卖出某只股票的全部持仓"""
        t212_ticker = self._t212_ticker(ticker)
        pos = self.get_position(t212_ticker)
        if not pos:
            print(f"  {ticker} ({t212_ticker}) 无持仓，跳过卖出")
            return None
        qty = float(pos.get("quantity", 0))
        if qty <= 0:
            return None
        body = {
            "ticker": t212_ticker,
            "quantity": qty,
        }
        result = self._post("/api/v0/equity/orders/market", body)
        print(f"  卖出 {ticker} ({t212_ticker}): {qty} 股 → 订单ID {result.get('id')}")
        return result

    def get_active_orders(self) -> list[dict]:
        return self._get("/api/v0/equity/orders")

    def cancel_order(self, order_id: str) -> None:
        self._delete(f"/api/v0/equity/orders/{order_id}")
        print(f"  已取消订单 {order_id}")

    # ── 行情 ────────────────────────────────────────────────
    def get_instruments(self) -> list[dict]:
        """获取 Trading212 支持的所有可交易股票列表"""
        time.sleep(1)  # 该接口限速 1次/50秒，调用前稍作等待
        return self._get("/api/v0/equity/metadata/instruments")
