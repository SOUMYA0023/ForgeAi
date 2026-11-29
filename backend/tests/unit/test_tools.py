import pytest

from app.tools.base import CsvTable, ToolContext
from app.tools.calculator import safe_eval
from app.tools.base import ToolError
from app.tools.registry import REGISTRY

TABLE = CsvTable("d1", "Parts", "parts.csv", ["code", "name", "price", "lead_days"], [["A-1", "Bolt", "2.50", "3"], ["B-2", "Nut", "1,200.00", "10"], ["C-3", "Gear", "40", "7"]])


def test_calculator_basic_and_percent():
    assert safe_eval("2*(3+4)") == 14
    assert safe_eval("15% of 200") == 30
    assert safe_eval("1,200 * 2") == 2400


@pytest.mark.parametrize("expr", ["__import__('os')", "open('x')", "(1).__class__", "2**1000", "a+1", "1/0"])
def test_calculator_rejects_unsafe(expr):
    with pytest.raises(ToolError):
        safe_eval(expr)


async def test_csv_lookup_filters_and_numeric_compare():
    ctx = ToolContext(csv_tables=[TABLE])
    r = await REGISTRY["csv_lookup"].execute({"filters": [{"column": "price", "op": ">", "value": 10}], "sort_by": "price"}, ctx)
    assert r.ok, r.error
    assert [row["code"] for row in r.output["rows"]] == ["C-3", "B-2"]
    r = await REGISTRY["csv_lookup"].execute({"filters": [{"column": "Code", "op": "=", "value": "a-1"}]}, ctx)
    assert r.ok and r.output["rows"][0]["name"] == "Bolt"


async def test_csv_lookup_rejects_unknown_column_and_injection():
    ctx = ToolContext(csv_tables=[TABLE])
    r = await REGISTRY["csv_lookup"].execute({"filters": [{"column": "price; DROP TABLE t", "op": "=", "value": 1}]}, ctx)
    assert not r.ok and "unknown column" in r.error
    r = await REGISTRY["csv_lookup"].execute({"filters": [{"column": "name", "op": "=", "value": "x' OR '1'='1"}]}, ctx)
    assert r.ok and r.output["matched"] == 0


async def test_csv_lookup_invalid_input_and_no_tables():
    r = await REGISTRY["csv_lookup"].execute({"filters": [{"column": "code", "op": "~~", "value": 1}]}, ToolContext(csv_tables=[TABLE]))
    assert not r.ok and "invalid input" in r.error
    r = await REGISTRY["csv_lookup"].execute({}, ToolContext())
    assert not r.ok and "no CSV" in r.error


async def test_datetime_tool():
    r = await REGISTRY["current_datetime"].execute({"timezone": "Europe/Oslo", "add_days": 10, "date_a": "2026-01-01", "date_b": "2026-01-31"}, ToolContext())
    assert r.ok and r.output["days_between"] == 30 and "target_date" in r.output
    r = await REGISTRY["current_datetime"].execute({"timezone": "Mars/Base"}, ToolContext())
    assert not r.ok


async def test_tool_timeout(monkeypatch):
    import asyncio

    tool = REGISTRY["calculator"]

    async def slow(args, ctx):
        await asyncio.sleep(5)

    monkeypatch.setattr(tool, "run", slow)
    monkeypatch.setattr(type(tool), "timeout_s", 0.05)
    r = await tool.execute({"expression": "1+1"}, ToolContext())
    assert not r.ok and "timed out" in r.error


async def test_csv_lookup_accepts_small_model_argument_shapes():
    ctx = ToolContext(csv_tables=[TABLE])
    for args in (
        {"filters": {"column": "code", "op": "==", "value": "B-2"}},
        {"column": "code", "value": "B-2"},
        {"code": "B-2"},
        {"filter": {"code": "B-2"}, "limit": "5"},
        {"filters": [{"column": "code", "value": "B-2"}], "columns": "['name', 'price']"},
        {"filters": [{"column": "code", "value": "B-2"}], "columns": ["['name'", "'price']", "colour"]},
    ):
        r = await REGISTRY["csv_lookup"].execute(args, ctx)
        assert r.ok and r.output["rows"][0]["name"] == "Nut", (args, r.error)
