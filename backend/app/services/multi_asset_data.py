"""Read-only market adapters and deterministic metrics adapted from FinAgent (MIT, PYC1234)."""
from datetime import date, datetime, timedelta, timezone
from math import isfinite, sqrt
from statistics import mean, stdev
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, Field, model_validator

from app.services.tools import ToolExecutionError


BINANCE = "https://data-api.binance.vision/api/v3/klines"
BINANCE_TICKER = "https://data-api.binance.vision/api/v3/ticker/24hr"
FRANKFURTER = "https://api.frankfurter.dev/v1"
TWELVE_DATA = "https://api.twelvedata.com"
CRYPTO = "get_crypto_performance"
FX = "get_exchange_rate"
US = "get_us_stock_data"
KNOWLEDGE = "search_financial_knowledge"
TOOLS = frozenset({CRYPTO, FX, US, KNOWLEDGE})
CRYPTO_TICKERS = ("BTC", "ETH", "SOL", "BNB", "ADA", "XRP", "DOGE")
CURRENCY = r"^[A-Z]{3}$"
INTERVALS = {"1h": (3_600_000, 8760), "4h": (14_400_000, 2190), "1d": (86_400_000, 365)}


class CryptoArgs(BaseModel, extra="forbid"):
    symbols: list[Annotated[str, Field(pattern=r"^(BTC|ETH|SOL|BNB|ADA|XRP|DOGE)USDT$")]] = Field(min_length=1, max_length=3)
    interval: Literal["1h", "4h", "1d"] = "1d"
    candles: int = Field(default=90, ge=2, le=365)
    field: Literal["performance", "quote"] = "performance"

    @model_validator(mode="after")
    def unique_symbols(self):
        if len(set(self.symbols)) != len(self.symbols):
            raise ValueError("交易对不能重复")
        return self


class FxArgs(BaseModel, extra="forbid"):
    base: str = Field(pattern=CURRENCY)
    quote: str = Field(pattern=CURRENCY)
    amount: float | None = Field(default=None, gt=0, le=1_000_000_000, allow_inf_nan=False)
    on: date | None = None

    @model_validator(mode="after")
    def validate_pair(self):
        if self.base == self.quote or (self.on and self.on > datetime.now(timezone.utc).date()):
            raise ValueError("请指定不同币种和已发生的日期")
        return self


class StockMarketArgs(BaseModel, extra="forbid"):
    symbol: str = Field(pattern=r"^[A-Z][A-Z0-9.]{0,7}$")
    field: Literal["quote", "earnings", "profile", "time_series"]
    sessions: int = Field(default=30, ge=2, le=252)


class KnowledgeArgs(BaseModel, extra="forbid"):
    query: str = Field(min_length=2, max_length=500)


def get_json(url, params, source, *, headers=None):
    try:
        response = httpx.get(url, params=params, headers=headers, timeout=6.0)
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        raise ToolExecutionError(f"{source} 返回 HTTP {status}。", retryable=status >= 500 or status == 429) from None
    except httpx.RequestError:
        raise ToolExecutionError(f"无法连接 {source}。") from None
    except ValueError:
        raise ToolExecutionError(f"{source} 返回的数据无法解析。", retryable=False) from None
    if isinstance(payload, dict) and (payload.get("status") == "error" or payload.get("code") is not None):
        raise ToolExecutionError(f"{source} 未提供此次请求的数据，请核对权限或服务状态。", retryable=False)
    return payload


def finite_number(value):
    if isinstance(value, bool):
        raise ValueError("Unexpected Boolean value")
    parsed = float(value)
    if not isfinite(parsed):
        raise ValueError("Non-finite value")
    return parsed


def positive(value):
    number = finite_number(value)
    if number <= 0:
        raise ValueError("Price or rate must be positive")
    return number


def timestamp(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()


def evidence(label, dataset, source, period, **data):
    return {"data_label": label, "dataset": dataset, "source": source, "period": period,
            "available": True, "is_demo": False, "retrieved_at": datetime.now(timezone.utc).isoformat(), **data}


def summarize_prices(prices, periods_per_year, risk_free_rate=0.03):
    prices = [positive(price) for price in prices]
    if len(prices) < 2:
        raise ValueError("至少需要两个收盘价")
    returns = [current / previous - 1 for previous, current in zip(prices, prices[1:])]
    annual_return = mean(returns) * periods_per_year
    annual_vol = stdev(returns) * sqrt(periods_per_year) if len(returns) > 1 else None
    peak, drawdown = prices[0], 0.0
    for price in prices:
        peak = max(peak, price)
        drawdown = min(drawdown, price / peak - 1)
    return {"total_return": prices[-1] / prices[0] - 1, "mean_return_annual": annual_return,
            "volatility_annual": annual_vol, "max_drawdown": drawdown,
            "sharpe_ratio": (annual_return - risk_free_rate) / annual_vol if annual_vol else None}


def get_crypto(args: CryptoArgs):
    if args.field == "quote":
        records = []
        for symbol in args.symbols:
            payload = get_json(BINANCE_TICKER, {"symbol": symbol}, "Binance")
            try:
                if payload["symbol"] != symbol or type(payload["closeTime"]) is not int:
                    raise ValueError("Incorrect ticker")
                records.append({"symbol": symbol, "price": positive(payload["lastPrice"]),
                                "change_pct": finite_number(payload["priceChangePercent"]),
                                "high": positive(payload["highPrice"]), "low": positive(payload["lowPrice"]),
                                "volume_base": finite_number(payload["volume"]), "time": timestamp(payload["closeTime"])})
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                raise ToolExecutionError(f"{symbol} 返回的行情快照缺少可核对的字段。", retryable=False) from None
        return evidence("Binance 公开现货行情", "crypto_quote", BINANCE_TICKER, "滚动 24 小时",
                        records=records, warnings=["成交量以各资产本身为单位，价格以 USDT 为单位。"])
    step, periods = INTERVALS[args.interval]
    cutoff = int(datetime.now(timezone.utc).timestamp() * 1000) // step * step
    series = {}
    for symbol in args.symbols:
        payload = get_json(BINANCE, {"symbol": symbol, "interval": args.interval,
                                     "limit": args.candles, "endTime": cutoff - 1}, "Binance")
        try:
            if not isinstance(payload, list) or any(row[6] != row[0] + step - 1 for row in payload):
                raise ValueError("Invalid intervals")
            closed = [(row[0], positive(row[4])) for row in payload if row[6] < cutoff]
            if any(type(open_ms) is not int or open_ms % step or open_ms < 0 for open_ms, _ in closed):
                raise ValueError("Invalid candle date")
            if len(closed) < 2 or any(right[0] - left[0] != step for left, right in zip(closed, closed[1:])):
                raise ValueError("Gaps in series")
            series[symbol] = dict(closed)
        except (TypeError, ValueError, IndexError, KeyError, OverflowError):
            raise ToolExecutionError(f"{symbol} 收盘序列不足、乱序或有缺口，无法计算。", retryable=False) from None
    common = sorted(set.intersection(*(set(values) for values in series.values())))
    if len(common) < 2:
        raise ToolExecutionError("交易对没有足够的共同收盘时间，无法比较。", retryable=False)
    if common[-1] != cutoff - step:
        raise ToolExecutionError("供应商未返回最近已收盘的 K 线，请缩短请求并稍后检查。", retryable=False)
    records = []
    for symbol, values in series.items():
        prices = [values[instant] for instant in common]
        summary = summarize_prices(prices, periods)
        records.append({"symbol": symbol, "unit": "USDT", "first_close": prices[0], "last_close": prices[-1],
                        "close_prices": prices, **summary})
    close_times = [timestamp(instant + step - 1) for instant in common]
    warnings = ["年化收益按算术平均计算，夏普比率采用 3% 年无风险利率假设。USDT 为报价单位。"]
    if len(common) < 30:
        warnings.append("少于 30 个共同收盘价，年化结果可能不稳定。")
    if len(common) < args.candles:
        warnings.append(f"请求 {args.candles} 条 K 线，共取得 {len(common)} 个对齐收盘点。")
    return evidence("Binance 公开现货行情", "crypto_performance", BINANCE,
                    f"{close_times[0]} 至 {close_times[-1]}", records=records, close_times=close_times,
                    interval=args.interval, periods_per_year=periods, risk_free_rate=0.03, warnings=warnings)


def get_fx(args: FxArgs):
    source = FRANKFURTER + (f"/{args.on.isoformat()}" if args.on else "/latest")
    payload = get_json(source, {"base": args.base, "symbols": args.quote}, "Frankfurter")
    try:
        actual_date = date.fromisoformat(payload["date"])
        if payload["base"] != args.base or actual_date > (args.on or datetime.now(timezone.utc).date()):
            raise ValueError("Incorrect pair/date")
        rate = positive(payload["rates"][args.quote])
        converted = finite_number(args.amount * rate) if args.amount is not None else None
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ToolExecutionError("Frankfurter 未返回与所请求币种或日期相符的有效汇率。", retryable=False) from None
    return evidence("Frankfurter 参考汇率", "exchange_rate", source, actual_date.isoformat(),
                    symbol=f"{args.base}/{args.quote}", base=args.base, quote=args.quote, rate=rate,
                    amount=args.amount, converted=converted,
                    requested_date=args.on.isoformat() if args.on else None,
                    warnings=["提供方可能返回指定日之前最近一个公布日的参考汇率。汇率不包含交易点差或费用。"])


def get_us_stock(args: StockMarketArgs, key):
    if not key or not key.strip() or key.startswith("your-"):
        raise ToolExecutionError("服务端尚未配置 Twelve Data API Key。", retryable=False)
    source = f"{TWELVE_DATA}/{args.field}"
    params = {"symbol": args.symbol, "country": "United States"}
    end_date = datetime.now(timezone.utc).date() - timedelta(days=1)
    if args.field == "time_series":
        params.update(interval="1day", outputsize=args.sessions, end_date=end_date.isoformat())
    payload = get_json(source, params, "Twelve Data",
                       headers={"Authorization": f"apikey {key}"})
    try:
        identity = payload.get("meta") if args.field in {"earnings", "time_series"} else payload
        period = payload.get("datetime") or "来源未提供统一时点"
        if not identity or identity["symbol"].upper() != args.symbol:
            raise ValueError("Provider did not confirm the approved symbol")
        if identity.get("country") and identity["country"] not in {"United States", "US"}:
            raise ValueError("Incorrect market")
        if args.field == "quote":
            if payload["currency"] != "USD":
                raise ValueError("Incorrect quote currency")
            data = {"price": positive(payload["close"]), "currency": "USD"}
        elif args.field == "profile":
            data = {name: str(payload[name])[:140] for name in ("name", "exchange", "sector", "industry")
                    if isinstance(payload.get(name), str) and payload[name].strip()}
        elif args.field == "time_series":
            if identity.get("currency") != "USD" or identity.get("interval") != "1day":
                raise ValueError("Unexpected series currency or interval")
            rows = sorted((date.fromisoformat(row["datetime"]), positive(row["close"])) for row in payload["values"])
            if len(rows) < 2 or len({when for when, _ in rows}) != len(rows) or rows[-1][0] > end_date:
                raise ValueError("Series unavailable")
            dates = [when.isoformat() for when, _ in rows]
            prices = [price for _, price in rows]
            period = f"{dates[0]} 至 {dates[-1]}"
            data = {"close_times": dates, "records": [{"symbol": args.symbol, "unit": "USD", "close_prices": prices,
                                                       **summarize_prices(prices, 252)}]}
        else:
            records = []
            for row in payload["earnings"][:8]:
                numbers = {name: finite_number(row[name]) for name in ("eps_estimate", "eps_actual")
                           if row.get(name) not in (None, "")}
                if numbers:
                    records.append({"date": date.fromisoformat(row["date"]).isoformat(), **numbers})
            data = {"records": records}
        if not data or (args.field == "earnings" and not data["records"]):
            raise ValueError("No matching data")
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        raise ToolExecutionError("Twelve Data 证据缺少可核对的标的、市场或数据字段。", retryable=False) from None
    warnings = ["数据覆盖与延迟取决于接口许可。"]
    if args.field == "time_series":
        warnings.append("按 252 个交易日年化，夏普比率采用 3% 年无风险利率，收益按供应商提供的日线收盘价计算。")
    return evidence("Twelve Data 美股数据", f"us_{args.field}", source, period,
                    symbol=args.symbol, **data, warnings=warnings)
