import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, ClassVar

from pydantic import BaseModel, ValidationError


@dataclass
class CsvTable:
    document_id: str
    name: str  # document title
    filename: str
    header: list[str]
    rows: list[list[str]]


@dataclass
class ToolContext:
    csv_tables: list[CsvTable] = field(default_factory=list)
    permissions: dict = field(default_factory=dict)


class ToolResult(BaseModel):
    tool: str
    ok: bool
    input: dict
    output: Any = None
    error: str | None = None
    ms: int = 0


class Tool:
    name: ClassVar[str]
    description: ClassVar[str]
    input_model: ClassVar[type[BaseModel]]
    output_description: ClassVar[str] = ""
    # Short phrases describing needs that justify attaching this tool (used to validate selection).
    selection_signals: ClassVar[list[str]]
    # Preconditions on the agent's documents, e.g. {"requires_csv": True}
    requirements: ClassVar[dict] = {}
    default_permissions: ClassVar[dict] = {}
    timeout_s: ClassVar[float] = 5.0

    @classmethod
    def spec(cls) -> dict:
        return {
            "name": cls.name,
            "description": cls.description,
            "input_schema": cls.input_model.model_json_schema(),
            "output": cls.output_description,
            "selection_signals": cls.selection_signals,
            "requirements": cls.requirements,
        }

    async def run(self, args: dict, ctx: ToolContext) -> Any:
        raise NotImplementedError

    def normalize(self, args):
        """Hook for tools to repair common small-model argument shapes before validation."""
        return args or {}

    async def execute(self, args: dict, ctx: ToolContext) -> ToolResult:
        start = time.monotonic()
        try:
            parsed = self.input_model.model_validate(self.normalize(args))
        except ValidationError as e:
            errs = "; ".join(f"{'.'.join(str(x) for x in er['loc'])}: {er['msg']}" for er in e.errors()[:5])
            return ToolResult(tool=self.name, ok=False, input=args or {}, error=f"invalid input: {errs}", ms=0)
        try:
            out = await asyncio.wait_for(self.run(parsed.model_dump(), ctx), timeout=self.timeout_s)
            return ToolResult(tool=self.name, ok=True, input=parsed.model_dump(), output=out, ms=int((time.monotonic() - start) * 1000))
        except asyncio.TimeoutError:
            return ToolResult(tool=self.name, ok=False, input=parsed.model_dump(), error=f"timed out after {self.timeout_s}s", ms=int((time.monotonic() - start) * 1000))
        except ToolError as e:
            return ToolResult(tool=self.name, ok=False, input=parsed.model_dump(), error=str(e), ms=int((time.monotonic() - start) * 1000))
        except Exception as e:
            return ToolResult(tool=self.name, ok=False, input=parsed.model_dump(), error=f"tool failed: {type(e).__name__}", ms=int((time.monotonic() - start) * 1000))


class ToolError(Exception):
    pass
