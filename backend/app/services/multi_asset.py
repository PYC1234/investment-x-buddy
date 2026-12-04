"""Run migrated FinAgent functions inside the X Buddy approval and evidence flow."""
import re
from pathlib import Path

from app.schemas.research import PlannedTask, ResearchPlan
from app.services.multi_asset_data import (
    CRYPTO, CRYPTO_TICKERS, FX, KNOWLEDGE, US, CryptoArgs, FxArgs, KnowledgeArgs,
    StockMarketArgs, evidence, get_crypto, get_fx, get_us_stock,
)
from app.services.planner import PlanResult
from app.services.report_validation import attach_validation
from app.services.symbols import ALIASES, SymbolResolutionError
from app.services.tools import RegisteredTool


MODE = "multi_asset"
CORPUS = Path(__file__).with_name("finagent_knowledge.md")
US_ALIASES = {"AAPL": "苹果", "MSFT": "微软", "NVDA": "英伟达", "TSLA": "特斯拉", "AMZN": "亚马逊",
              "GOOGL": "谷歌", "META": "Meta", "MSTR": "MicroStrategy"}
FX_NAMES = {"美元": "USD", "人民币": "CNY", "欧元": "EUR", "日元": "JPY", "英镑": "GBP", "港币": "HKD", "港元": "HKD"}
KNOWN_TERMS = {
    "收益率": ("收益率", "年化收益", "总收益", "return", "cagr"),
    "波动率": ("波动率", "volatility"),
    "风险指标": ("回撤", "夏普", "drawdown", "sharpe"),
    "技术指标": ("移动平均线", "macd", "rsi"),
    "比较分析": ("相关性", "correlation", "对齐", "可比", "比较"),
    "数据处理": ("缺失值", "异常值", "交易日历", "时间对齐"),
    "美股基础": ("标普", "sp500"),
    "加密货币基础": ("加密货币", "交易对", "usdt"),
}
DEFINITION = r"什么是|是什么|什么意思|怎么算|怎么计算|定义|公式|解释|低于零|金融知识库"
CRYPTO_WINDOW = r"(?:近|最近|过去)\s*(\d{1,4})\s*(?:天|日)"
CRYPTO_INTERVAL = r"[14]\s*小时|\b[14]h\b"
US_WINDOW = r"(?:最近|过去|近)\s*(\d{1,3})\s*(?:个\s*)?交易日"


def asks_about_a_share(goal):
    return (re.search(r"(?<![a-zA-Z0-9])(?:00|30|60|68)\d{4}(?:\.(?:SH|SZ))?(?![a-zA-Z0-9]|\s*(?:美元|人民币|欧元|日元|英镑|港[币元]))|A股|A 股", goal, re.I)
            or any(alias in goal.lower() for aliases in ALIASES.values() for alias in aliases))


def knowledge_records(query):
    lower = query.lower()
    terms = set(re.findall(r"[a-z][a-z0-9]+", lower))
    for sequence in re.findall(r"[一-鿿]+", lower):
        terms.update(sequence[i:i + 2] for i in range(len(sequence) - 1))
    ranked = []
    for section in re.split(r"(?m)^## ", CORPUS.read_text(encoding="utf-8"))[1:]:
        title, _, text = section.strip().partition("\n")
        direct = sum(alias in lower for alias in KNOWN_TERMS.get(title, ()))
        score = sum(3 if term in title else 1 for term in terms if term in section.lower())
        if direct or score >= 3:
            ranked.append((direct, score, {"title": title, "text": text.strip()}))
    if any(direct for direct, _, _ in ranked):
        ranked = [entry for entry in ranked if entry[0]]
    return [record for _, _, record in sorted(ranked, key=lambda item: (-item[0], -item[1]))[:3]]


def search_knowledge(args):
    records = knowledge_records(args.query)
    return evidence("FinAgent 金融示例知识库", "financial_knowledge", "finagent_knowledge.md", "本地知识条目",
                    records=records, available=bool(records),
                    quality={"usable": bool(records), "status": "PASS" if records else "FAIL", "issues": []},
                    warnings=["金融概念说明来自迁移的项目语料。"])


def register_multi_asset_tools(registry, settings):
    key = settings.twelve_data_api_key.get_secret_value() if settings.twelve_data_api_key else ""
    for tool in (
        RegisteredTool(CRYPTO, "读取同一报价币种已收盘 K 线，比较确定性收益和风险指标。", CryptoArgs,
                       get_crypto, "Binance 公开现货行情", "加密货币收益与风险"),
        RegisteredTool(FX, "按公布日读取参考汇率，可按指定金额换算。", FxArgs,
                       get_fx, "Frankfurter 参考汇率", "外汇换算"),
        RegisteredTool(US, "读取单只美股的报价、日线、公司资料或每股收益。", StockMarketArgs,
                       lambda args: get_us_stock(args, key), "Twelve Data 美股数据", "美股",
                       "需要服务端 Twelve Data API Key；数据范围以接口权限为准"),
        RegisteredTool(KNOWLEDGE, "从本地 FinAgent 语料检索金融概念与计算口径。", KnowledgeArgs,
                       search_knowledge, "FinAgent 金融示例知识库", "金融概念"),
    ):
        registry.register(tool)


def task(tool, title, args, rationale):
    return PlannedTask(tool_name=tool, title=title, arguments=args.model_dump(mode="json"), rationale=rationale)


def detected_assets(goal):
    crypto = list(dict.fromkeys(match[1].upper() + "USDT" for match in re.finditer(
        r"(?<![A-Z0-9])(" + "|".join(CRYPTO_TICKERS) + r")(?:\s*/?\s*USDT)?(?![A-Z0-9])", goal, re.I)))
    for name, ticker in (("比特币", "BTCUSDT"), ("以太坊", "ETHUSDT")):
        if name in goal and ticker not in crypto:
            crypto.append(ticker)
    named_us = [symbol for symbol, name in US_ALIASES.items()
                if re.search(rf"(?<![A-Z0-9]){symbol}(?![A-Z0-9])", goal, re.I)
                or (name.isascii() is False and name in goal)]
    explicit_us = re.findall(r"(?:美股|US:)\s*([A-Z][A-Z0-9.]{0,7})(?![A-Z0-9.])", goal, re.I)
    explicit_us = [token.upper() for token in explicit_us]
    prefixed = [token.removesuffix(".US") for token in explicit_us if token not in {*CRYPTO_TICKERS, "ETF"}]
    stocks = list(dict.fromkeys([*named_us, *prefixed]))
    explicit_fx = re.findall(r"(?<![A-Z0-9])([A-Z]{3})\s*[/兑对]\s*([A-Z]{3})(?![A-Z0-9])", goal.upper())
    if crypto and any(pair[0] in CRYPTO_TICKERS or pair[1] in CRYPTO_TICKERS for pair in explicit_fx):
        raise SymbolResolutionError("加密货币研究当前使用 USDT 现货报价，请确认交易对。")
    if len(set(explicit_fx)) > 1:
        raise SymbolResolutionError("每次外汇研究支持一个币种对，请先选定要查询的币种。")
    named_fx = re.search(r"(" + "|".join(FX_NAMES) + r")\s*(?:兑(?:换)?|(?:能|可以)?换成?|对|折合)\s*(?:多少)?\s*(" + "|".join(FX_NAMES) + r")", goal)
    fx = explicit_fx[0] if explicit_fx else tuple(FX_NAMES[name] for name in named_fx.groups()) if named_fx else None
    return crypto, stocks, fx


def build_multi_asset_plan(goal, registry):
    crypto, stocks, fx = detected_assets(goal)
    asks_knowledge = re.search(DEFINITION, goal, re.I) and any(
        term in goal.lower() for terms in KNOWN_TERMS.values() for term in terms
    )
    asks_knowledge = bool(asks_knowledge or "金融知识库" in goal)
    a_share = asks_about_a_share(goal)
    requested_markets = sum(map(bool, (crypto, stocks, fx)))
    if requested_markets > 1 or (requested_markets and a_share):
        raise SymbolResolutionError("请分开研究不同市场。现有收益风险对比支持同一 USDT 报价的加密现货交易对。")
    if a_share or not (requested_markets or asks_knowledge):
        return None
    tasks = []
    if crypto:
        if len(crypto) > 3:
            raise SymbolResolutionError("一次最多比较三个 USDT 交易对。")
        date_range = re.search(CRYPTO_WINDOW, goal)
        interval = "1h" if re.search(r"1\s*小时|\b1h\b", goal, re.I) else "4h" if re.search(r"4\s*小时|\b4h\b", goal, re.I) else "1d"
        observations_per_day = {"1d": 1, "4h": 6, "1h": 24}[interval]
        candles = int(date_range[1]) * observations_per_day if date_range else 90
        if not 2 <= candles <= 365:
            raise SymbolResolutionError("指定时间窗超出可取范围。每个交易对可取 2–365 条已收盘 K 线。")
        label = "、".join(crypto)
        wants_quote = re.search(r"价格|现价|行情快照|24\s*(?:小时|h)|成交量|报价", goal, re.I)
        wants_trend = re.search(r"收益|波动|回撤|夏普|走势|比较|对比|K线", goal, re.I) or date_range
        if wants_quote:
            tasks.append(task(CRYPTO, f"{label} 现货报价与 24 小时行情", CryptoArgs(symbols=crypto, field="quote"),
                              "读取现货最新报价与滚动 24 小时行情。"))
        if not wants_quote or wants_trend:
            args = CryptoArgs(symbols=crypto, interval=interval, candles=candles)
            tasks.append(task(CRYPTO, f"{label} 近 {candles} 个收盘点的收益与风险", args,
                              "取同一时点的已收盘 K 线，以对齐的收盘价计算收益和风险。"))
    if fx:
        amount = re.search(r"(?<![\d.-])(\d+(?:\.\d+)?)\s*(?:" + re.escape(fx[0]) + "|" +
                           "|".join(name for name, code in FX_NAMES.items() if code == fx[0]) + r")", goal, re.I)
        on = re.search(r"\b\d{4}-\d{2}-\d{2}\b", goal)
        args = FxArgs(base=fx[0], quote=fx[1], amount=float(amount[1]) if amount else None, on=on[0] if on else None)
        tasks.append(task(FX, f"{fx[0]}/{fx[1]} 参考汇率", args, "核对供应商公布日期并按需要换算金额。"))
    if stocks:
        if len(stocks) > 1:
            raise SymbolResolutionError("目前美股报价和公司资料支持单只标的，请分别研究。")
        fields = [field for field, pattern in (("quote", r"报价|股价|行情"), ("earnings", r"财报|每股收益|EPS|盈利"),
                  ("profile", r"公司资料|公司简介|概况"), ("time_series", r"走势|日线|交易日|回撤|波动|区间收益"))
                  if re.search(pattern, goal, re.I)]
        for field in fields or ["quote"]:
            label = {"quote": "行情快照", "earnings": "每股收益披露", "profile": "公司资料", "time_series": "交易日收盘走势"}[field]
            window = re.search(US_WINDOW, goal) if field == "time_series" else None
            sessions = int(window[1]) if window else 30
            if not 2 <= sessions <= 252:
                raise SymbolResolutionError("美股日线支持 2–252 个交易日。")
            tasks.append(task(US, f"{stocks[0]} {label}", StockMarketArgs(symbol=stocks[0], field=field, sessions=sessions),
                              "读取 Twelve Data 返回的已批准美股标的字段。"))
    if asks_knowledge:
        tasks.append(task(KNOWLEDGE, "核对金融概念和计算口径", KnowledgeArgs(query=goal[:500]),
                          "检索 FinAgent 迁入的本地金融知识条目，并展示原文。"))
    for step in tasks:
        registry.validate(step.tool_name, step.arguments)
    return PlanResult(ResearchPlan(research_goal=goal, tasks=tasks, scope=[step.title for step in tasks],
                                   limitations=["收益与风险仅反映取到的历史样本。不同市场的资产目前分别研究。"]), MODE)


def revise_multi_asset_window(goal, feedback):
    window = re.fullmatch(r"(?:把时间范围)?(?:改成|改为|只看)\s*(?:最近|过去|近)?\s*(\d{1,3})\s*((?:个\s*)?交易日|天|日)[。！]?", feedback)
    if not window:
        return None
    use_trading_days = "交易日" in window[2]
    crypto, stocks, _ = detected_assets(goal)
    if (use_trading_days and not stocks) or (not use_trading_days and not crypto):
        raise SymbolResolutionError("加密行情请用自然日修改区间，美股日线请用交易日。")
    period = f"最近 {window[1]} {'个交易日' if use_trading_days else '天'}"
    updated, count = re.subn(US_WINDOW if use_trading_days else CRYPTO_WINDOW, period, goal, count=1)
    return updated if count else f"{goal.rstrip('。？ ')}，查看{period}走势"


def build_multi_asset_report(run, items, status, stop_reason):
    findings, missing = [], []
    used_task_ids = set()
    for item in items:
        data, eid = item["data"], item["id"]
        missing.extend(data.get("warnings", []))
        if not data["available"]:
            missing.append(f"{item['title']}没有可用记录。")
            continue
        used_task_ids.add(item["task_id"])
        dataset = data["dataset"]
        if dataset in {"crypto_performance", "us_time_series"}:
            for index, row in enumerate(data["records"]):
                fields = [("total_return", "区间收益"), ("mean_return_annual", "算术年化收益"), ("volatility_annual", "年化波动"),
                          ("max_drawdown", "最大回撤"), ("sharpe_ratio", "夏普比率")]
                metrics = [f"{label} {row[field]:.2f}" if field == "sharpe_ratio" else f"{label} {row[field]:.2%}"
                           for field, label in fields if row[field] is not None]
                claims = [{"evidence_id": eid, "field": f"records.{index}.{field}", "value": row[field],
                           "unit": "无量纲" if field == "sharpe_ratio" else "比率", "basis": label, "period": data["period"]}
                          for field, label in fields if row[field] is not None]
                if row["sharpe_ratio"] is None:
                    metrics.append("样本不足或波动为零，夏普比率不可计算")
                findings.append({"task": row["symbol"], "statement": f"{row['symbol']}（{len(data['close_times'])} 个对齐收盘点）："
                                 + "，".join(metrics) + "。", "kind": "computed", "evidence_ids": [eid], "claims": claims})
        elif dataset == "crypto_quote":
            for row in data["records"]:
                findings.append({"task": row["symbol"] + " 报价",
                                 "statement": f"{row['symbol']} 接口报价 {row['price']:,.6g} USDT，24 小时涨跌 {row['change_pct']:+.2f}%，"
                                              f"区间 {row['low']:,.6g} 至 {row['high']:,.6g} USDT，成交 {row['volume_base']:,.6g} {row['symbol'][:-4]}。"
                                              f" 供应商记录时点 {row['time']}。",
                                 "kind": "observed", "evidence_ids": [eid]})
        elif dataset == "exchange_rate":
            conversion = f"。{data['amount']:g} {data['base']} 折算约 {data['converted']:,.2f} {data['quote']}" if data["amount"] is not None else ""
            findings.append({"task": item["title"], "statement": f"{data['period']} 的参考汇率：1 {data['base']} = {data['rate']:.6g} {data['quote']}{conversion}。",
                             "kind": "computed" if conversion else "observed", "evidence_ids": [eid]})
        elif dataset == "financial_knowledge":
            findings.extend({"task": row["title"], "statement": row["text"], "kind": "observed", "evidence_ids": [eid]}
                            for row in data["records"])
        elif dataset == "us_quote":
            findings.append({"task": item["title"], "statement": f"{data['symbol']} 的接口报价为 {data['price']:,.2f} USD（{data['period']}）。",
                             "kind": "observed", "evidence_ids": [eid]})
        elif dataset == "us_profile":
            fields = [data[key] for key in ("name", "exchange", "sector", "industry") if data.get(key)]
            findings.append({"task": item["title"], "statement": " · ".join(fields), "kind": "observed", "evidence_ids": [eid]})
        elif dataset == "us_earnings":
            rows = [f"{row.get('date', '日期未提供')}：实际 EPS {row.get('eps_actual', '—')}，预估 {row.get('eps_estimate', '—')}"
                    for row in data["records"]]
            findings.append({"task": item["title"], "statement": "；".join(rows), "kind": "observed", "evidence_ids": [eid]})
    waiting = [step for step in run["tasks"] if step["id"] not in used_task_ids]
    missing.extend(f"{step['title']}：{step.get('error') or '未取得可用证据'}" for step in waiting)
    if stop_reason:
        missing.append(stop_reason)
    covered = "LIMITED" if waiting else "SCOPED_EVIDENCE_COLLECTED"
    report = {"title": run["goal"], "status": status, "coverage_status": covered,
              "data_notice": "行情、汇率和金融概念分别标注来源和时点。",
              "executive_summary": f"取得 {len(used_task_ids)}/{len(run['tasks'])} 个任务的可用证据。",
              "missing_information": list(dict.fromkeys(missing)), "findings": findings, "evidence_ids": [item["id"] for item in items],
              "research_review": {"coverage_status": covered, "missing_evidence": [step["title"] for step in waiting],
                                  "proposed_tasks": [], "supplement_rounds": 0, "max_supplement_rounds": 0}}
    return attach_validation(report, items)


def answer_multi_asset_question(run, question, registry):
    if asks_about_a_share(question):
        return {"period": None, "message": "这次追问涉及 A 股，请新建研究选择对应标的。", "findings": [], "draft_goal": None}
    previous = run["plan"]["tasks"]
    crypto, stocks, fx = detected_assets(run["goal"])
    date_or_window = re.search(CRYPTO_WINDOW + "|" + US_WINDOW + r"|\d{4}-\d{2}-\d{2}|刷新|重新取数|最新取数", question)
    question_assets = detected_assets(question)
    if not any(question_assets):
        if crypto and (date_or_window or re.search(CRYPTO_INTERVAL + r"|现价|行情快照|成交量|报价", question, re.I)):
            question = "、".join(crypto) + " " + question
        elif fx and (date_or_window or re.match(r"\s*\d+(?:\.\d+)?\s*(?:元)?\s*(?:呢|能换)", question)):
            amount = re.match(r"\s*(\d+(?:\.\d+)?)\s*(?:元)?\s*(?:呢|能换)", question)
            question = (f"{amount[1]} {fx[0]} " if amount else question + " ") + "/".join(fx)
        elif stocks and (date_or_window or re.search(r"股价|报价|EPS|每股收益|公司简介|公司资料", question, re.I)):
            question = f"美股 {stocks[0]} {question}"
    requested = build_multi_asset_plan(question, registry)
    report = run["report"]
    findings = report.get("findings", [])
    if requested:
        if all(step.tool_name == KNOWLEDGE for step in requested.plan.tasks):
            if any(step["tool_name"] == KNOWLEDGE and step["arguments"]["query"] == question for step in previous):
                return {"period": None, "message": "该术语的知识证据如下。", "findings": findings, "draft_goal": None}
            return {"period": None, "message": "可以在原对话里补查该概念。", "findings": [],
                    "draft_goal": question, "draft_kind": "knowledge"}
        proposed_assets = detected_assets(question)
        if ((proposed_assets[0] and not set(proposed_assets[0]) <= set(crypto))
                or (proposed_assets[1] and not set(proposed_assets[1]) <= set(stocks))
                or (proposed_assets[2] and proposed_assets[2] != fx)):
            return {"period": None, "message": "这次追问涉及新的研究标的，请新建研究确认范围。", "findings": [], "draft_goal": None}
        for step in requested.plan.tasks:
            old_args = [old["arguments"] for old in previous if old["tool_name"] == step.tool_name]
            args = step.arguments
            if step.tool_name == FX and not args["amount"] and not args["on"] and not date_or_window:
                continue
            if step.tool_name == CRYPTO and args["field"] == "performance" and not date_or_window and not re.search(CRYPTO_INTERVAL, question, re.I):
                if any(old.get("field", "performance") == "performance" for old in old_args):
                    continue
            if step.tool_name != KNOWLEDGE and (args not in old_args or re.search(r"刷新|重新取数|最新取数", question)):
                return {"period": None, "message": "这次追问需要补查数据。确认新版计划后再取数。", "findings": [], "draft_goal": question}
        if proposed_assets[0] and set(proposed_assets[0]) != set(crypto):
            findings = [finding for finding in findings if any(finding["task"].startswith(symbol) for symbol in proposed_assets[0])]
    return {"period": None, "message": "以下是当前研究保存的计算、取数和知识依据。" if findings else "这轮研究没有取得可用证据。",
            "findings": findings, "draft_goal": None}
