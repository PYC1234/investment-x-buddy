from datetime import datetime, timezone

import pytest

from app.core.config import Settings
from app.services import multi_asset_data
from app.services.multi_asset import build_multi_asset_plan
from app.services.runs import build_run_service
from app.services.symbols import SymbolResolutionError
from test_run_flow import api_client


def service_at(tmp_path, **kwargs):
    settings = Settings(_env_file=None, sqlite_path=tmp_path / "market.db", planner_mode="fixture",
                        execution_mode="inline", fuyao_api_key=None, **kwargs)
    return settings, build_run_service(settings)


@pytest.mark.anyio
async def test_compare_and_knowledge_enter_approval_and_keep_evidence(monkeypatch, tmp_path):
    settings, service = service_at(tmp_path)
    calls = []
    def prices(url, params, label):
        calls.append((url, params))
        cutoff = params["endTime"] + 1
        step = 86400000
        closes = [100, 120, 90] if params["symbol"] == "BTCUSDT" else [100, 105, 110]
        return [[cutoff - (3 - i) * step, "0", "0", "0", str(close), "0", cutoff - (2 - i) * step - 1]
                for i, close in enumerate(closes)]

    monkeypatch.setattr(multi_asset_data, "get_json", prices)
    async with await api_client(settings, service) as client:
        run = (await client.post("/api/v1/runs", json={"goal": "比较 BTC 和 ETH 最近 90 天的回撤并解释夏普比率"})).json()
        path = f"/api/v1/runs/{run['id']}"
        assert run["status"] == "PENDING_APPROVAL" and run["planner_mode"] == "multi_asset"
        assert calls == []
        assert {step["tool_name"] for step in run["tasks"]} == {"get_crypto_performance", "search_financial_knowledge"}
        revision = await client.post(path + "/revise-plan", json={"plan_version": 1, "expected_updated_at": run["updated_at"],
                                     "goal": run["goal"], "feedback": "改为近 3 天"})
        assert revision.status_code == 200, revision.text
        assert calls == []
        stale = await client.post(path + "/approve", json={"plan_version": 1,
                                  "allowed_tools": [step["tool_name"] for step in run["tasks"]]})
        assert stale.status_code == 409
        approved = (await client.post(path + "/approve", json={"plan_version": 2,
                    "allowed_tools": [step["tool_name"] for step in run["tasks"]]})).json()
        assert approved["status"] == "COMPLETE", approved
        result = service.get_report(run["id"])
        by_task = {item["task"]: item for item in result["findings"]}
        assert "最大回撤 -25.00%" in by_task["BTCUSDT"]["statement"]
        assert "区间收益 10.00%" in by_task["ETHUSDT"]["statement"]
        assert "夏普比率" in by_task["风险指标"]["statement"]
        assert by_task["BTCUSDT"]["evidence_ids"]
        assert all(not item["is_demo"] for item in service.get_evidence(run["id"]))
        assert len(calls) == 2
        assert all(params["limit"] == 3 for _, params in calls)
        followup = (await client.post(path + "/followup", json={"question": "回撤的数据来源呢？"})).json()
        assert followup["findings"] and len(calls) == 2
        changed = (await client.post(path + "/followup", json={"question": "SOL 的回撤呢？"})).json()
        assert not changed["findings"] and "新建研究" in changed["message"]
        window = (await client.post(path + "/followup", json={"question": "近 30 天呢？"})).json()
        assert "BTCUSDT" in window["draft_goal"] and "ETHUSDT" in window["draft_goal"]
        assert not window["findings"] and len(calls) == 2


def test_fx_conversion_uses_reported_day_and_stock_data_requires_key(monkeypatch, tmp_path):
    _, service = service_at(tmp_path)
    monkeypatch.setattr(multi_asset_data, "get_json", lambda url, params, label: {
        "base": "USD", "date": "2025-01-03", "rates": {"CNY": 7.2},
    })
    fx = build_multi_asset_plan("2025-01-05 的 100 美元能换多少人民币？", service.registry).plan.tasks[0]
    row, _ = service.registry.execute(fx.tool_name, service.registry.validate(fx.tool_name, fx.arguments))
    assert row["requested_date"] == "2025-01-05" and row["period"] == "2025-01-03"
    assert row["converted"] == 720
    us = build_multi_asset_plan("美股 AAPL 公司资料和 EPS", service.registry)
    assert [step.arguments["field"] for step in us.plan.tasks] == ["earnings", "profile"]
    with pytest.raises(multi_asset_data.ToolExecutionError, match="API Key"):
        multi_asset_data.get_us_stock(multi_asset_data.StockMarketArgs(symbol="AAPL", field="quote"), "")
    with pytest.raises(SymbolResolutionError, match="分开研究"):
        build_multi_asset_plan("比较 AAPL 和 BTC", service.registry)
    with pytest.raises(SymbolResolutionError, match="USDT"):
        build_multi_asset_plan("BTC/USD 价格", service.registry)
    assert build_multi_asset_plan("BTC 当前价格和 24 小时成交量", service.registry).plan.tasks[0].arguments["field"] == "quote"
    assert build_multi_asset_plan("贵州茅台 2025 年经营现金流为什么下降？", service.registry) is None


def test_crypto_rejects_gapped_candles(monkeypatch):
    step = 86400000
    cutoff = int(datetime.now(timezone.utc).timestamp() * 1000) // step * step
    monkeypatch.setattr(multi_asset_data, "get_json", lambda *_: [
        [cutoff - step * 3, "", "", "", "100", "", cutoff - step * 2 - 1],
        [cutoff - step, "", "", "", "105", "", cutoff - 1],
    ])
    with pytest.raises(multi_asset_data.ToolExecutionError, match="缺口"):
        multi_asset_data.get_crypto(multi_asset_data.CryptoArgs(symbols=["BTCUSDT"], candles=2))
