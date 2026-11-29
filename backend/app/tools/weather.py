import time

import httpx
from pydantic import BaseModel, Field

from app.tools.base import Tool, ToolError

_cache: dict[tuple, tuple[float, dict]] = {}
_TTL = 900


class WeatherInput(BaseModel):
    place: str = Field(..., min_length=2, max_length=100)
    start_date: str | None = Field(None, description="ISO date, default today")
    end_date: str | None = Field(None, description="ISO date, max 14 days ahead")


class WeatherTool(Tool):
    name = "weather"
    description = "Daily weather forecast (Open-Meteo) for a named place and date range up to 14 days ahead."
    input_model = WeatherInput
    output_description = "{place, latitude, longitude, daily:[{date, temp_max_c, temp_min_c, precipitation_mm, wind_max_kmh}]}"
    selection_signals = [
        "weather forecast for a place",
        "temperature, rain or wind conditions",
        "whether conditions allow an outdoor activity on a date",
    ]
    timeout_s = 5.0

    async def run(self, args, ctx):
        key = (args["place"].lower(), args.get("start_date"), args.get("end_date"))
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < _TTL:
            return {**hit[1], "cached": True}
        async with httpx.AsyncClient(timeout=4.5) as client:
            g = await client.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": args["place"], "count": 1})
            g.raise_for_status()
            results = g.json().get("results") or []
            if not results:
                raise ToolError(f"place not found: {args['place']!r}")
            loc = results[0]
            params = {
                "latitude": loc["latitude"],
                "longitude": loc["longitude"],
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max",
                "timezone": "auto",
            }
            if args.get("start_date"):
                params["start_date"] = args["start_date"]
                params["end_date"] = args.get("end_date") or args["start_date"]
            f = await client.get("https://api.open-meteo.com/v1/forecast", params=params)
            if f.status_code == 400:
                raise ToolError("date range outside the forecast window")
            f.raise_for_status()
            d = f.json().get("daily", {})
        daily = [
            {"date": t, "temp_max_c": hi, "temp_min_c": lo, "precipitation_mm": p, "wind_max_kmh": w}
            for t, hi, lo, p, w in zip(
                d.get("time", []), d.get("temperature_2m_max", []), d.get("temperature_2m_min", []), d.get("precipitation_sum", []), d.get("wind_speed_10m_max", [])
            )
        ]
        out = {"place": f"{loc.get('name')}, {loc.get('country', '')}".strip(", "), "latitude": loc["latitude"], "longitude": loc["longitude"], "daily": daily}
        _cache[key] = (time.time(), out)
        return out
