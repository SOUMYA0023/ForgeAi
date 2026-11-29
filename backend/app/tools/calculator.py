import ast
import math
import operator
import re

from pydantic import BaseModel, Field

from app.tools.base import Tool, ToolError

_BIN = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"round": round, "min": min, "max": max, "abs": abs, "sqrt": math.sqrt, "sum": lambda *a: sum(a), "ceil": math.ceil, "floor": math.floor}
_MAX_POW = 100
_MAX_LEN = 300


def safe_eval(expression: str) -> float:
    if len(expression) > _MAX_LEN:
        raise ToolError("expression too long")
    expr = expression.replace("×", "*").replace("÷", "/").replace("^", "**").replace(",", "")
    # "15%" means 15/100; modulo is not offered to keep percentages unambiguous
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", expr)
    expr = re.sub(r"\bof\b", "*", expr)
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise ToolError(f"cannot parse expression: {expression!r}") from e

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > _MAX_POW:
                raise ToolError("exponent too large")
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ToolError("division by zero")
            return _BIN[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            return _UNARY[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        raise ToolError(f"unsupported element in expression: {type(node).__name__}")

    result = ev(tree)
    if isinstance(result, float) and (math.isnan(result) or math.isinf(result)):
        raise ToolError("result is not a finite number")
    return result


class CalculatorInput(BaseModel):
    expression: str = Field(..., min_length=1, max_length=_MAX_LEN, description="Arithmetic expression, e.g. '12 * 45.5 + 3%' ")


class CalculatorTool(Tool):
    name = "calculator"
    description = "Evaluate arithmetic: + - * / ** parentheses, percentages (15%), round/min/max/abs/sqrt/sum."
    input_model = CalculatorInput
    output_description = "{expression, result}"
    selection_signals = [
        "compute totals or sums",
        "multiply quantity by unit price",
        "calculate percentages or discounts",
        "arithmetic on numbers from documents",
        "compare costs numerically",
    ]
    timeout_s = 2.0

    async def run(self, args, ctx):
        value = safe_eval(args["expression"])
        if isinstance(value, float):
            value = round(value, 6)
        return {"expression": args["expression"], "result": value}
