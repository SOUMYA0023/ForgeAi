"""Tool registry. Adding a tool = one new class file + one line in TOOL_CLASSES."""
from app.tools.base import Tool
from app.tools.calculator import CalculatorTool
from app.tools.csv_lookup import CsvLookupTool
from app.tools.datetime_tool import CurrentDateTimeTool
from app.tools.weather import WeatherTool

TOOL_CLASSES: list[type[Tool]] = [CsvLookupTool, CalculatorTool, WeatherTool, CurrentDateTimeTool]
REGISTRY: dict[str, Tool] = {cls.name: cls() for cls in TOOL_CLASSES}


def get_tool(name: str) -> Tool | None:
    return REGISTRY.get(name)


def registry_specs() -> list[dict]:
    return [t.spec() for t in REGISTRY.values()]
