import asyncio
from typing import Literal

import duckdb
from pydantic import BaseModel, Field

from app.tools.base import CsvTable, Tool, ToolError

Op = Literal["=", "!=", "<", "<=", ">", ">=", "contains"]


class Filter(BaseModel):
    column: str
    op: Op = "="
    value: str | float | int


_OP_ALIASES = {"==": "=", "eq": "=", "equals": "=", "is": "=", "ne": "!=", "<>": "!=", "lt": "<", "lte": "<=", "gt": ">", "gte": ">=", "like": "contains", "includes": "contains", "has": "contains"}
_RESERVED = {"file", "filters", "filter", "columns", "sort_by", "descending", "limit", "column", "op", "operator", "value"}


def normalize_args(raw) -> dict:
    """Small models rarely emit the exact schema. Normalise the common shapes deterministically before validation:
    a single filter object, top-level column/op/value, {"part_number": "X"} shorthand, operator aliases, string limits."""
    a = dict(raw or {}) if isinstance(raw, dict) else {}
    filters = a.get("filters", a.get("filter"))
    if isinstance(filters, dict):
        filters = [filters] if "column" in filters else [{"column": k, "op": "=", "value": v} for k, v in filters.items()]
    filters = list(filters or [])
    if "column" in a and "value" in a:
        filters.append({"column": a["column"], "op": a.get("op") or a.get("operator") or "=", "value": a["value"]})
    for k, v in list(a.items()):
        if k not in _RESERVED and isinstance(v, (str, int, float)):
            filters.append({"column": k, "op": "=", "value": v})
    clean = []
    for f in filters:
        if isinstance(f, dict) and "column" in f and "value" in f:
            op = str(f.get("op") or f.get("operator") or "=").strip().lower()
            clean.append({"column": str(f["column"]), "op": _OP_ALIASES.get(op, op), "value": f["value"]})
    out = {"filters": clean}
    for k in ("file", "sort_by", "descending"):
        if a.get(k) not in (None, ""):
            out[k] = a[k]
    cols = a.get("columns")
    if isinstance(cols, str):
        cols = cols.split(",")
    if isinstance(cols, list):
        # '["unit_price", "currency"]' arrives as one string or as fragments with brackets and quotes
        cols = [str(c).strip().strip("[]'\" ").strip() for c in cols]
        cols = [c for c in cols if c]
    if cols:
        out["columns"] = cols
    if a.get("limit") not in (None, ""):
        try:
            out["limit"] = max(1, min(50, int(a["limit"])))
        except (TypeError, ValueError):
            pass
    return out


class CsvLookupInput(BaseModel):
    file: str | None = Field(None, description="Document name or filename; optional when the agent has one table")
    filters: list[Filter] = Field(default_factory=list, max_length=8)
    columns: list[str] = Field(default_factory=list, max_length=30, description="Columns to return; empty = all")
    sort_by: str | None = None
    descending: bool = False
    limit: int = Field(10, ge=1, le=50)


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _resolve_table(tables: list[CsvTable], file: str | None) -> CsvTable:
    if not tables:
        raise ToolError("this agent has no CSV documents")
    if file is None:
        if len(tables) == 1:
            return tables[0]
        raise ToolError(f"specify 'file'; available: {[t.name for t in tables]}")
    f = file.lower().strip()
    for t in tables:
        if f in (t.name.lower(), t.filename.lower(), t.filename.lower().rsplit('.', 1)[0]):
            return t
    for t in tables:
        if f in t.name.lower() or f in t.filename.lower():
            return t
    raise ToolError(f"unknown file {file!r}; available: {[t.name for t in tables]}")


def _resolve_column(table: CsvTable, col: str) -> str:
    for h in table.header:
        if h == col:
            return h
    lowered = {h.lower().replace("_", " ").strip(): h for h in table.header}
    key = col.lower().replace("_", " ").strip()
    if key in lowered:
        return lowered[key]
    raise ToolError(f"unknown column {col!r}; columns are {table.header}")


def run_query(table: CsvTable, args: dict) -> dict:
    con = duckdb.connect(":memory:")
    try:
        cols_sql = ", ".join(f"{_quote_ident(h)} VARCHAR" for h in table.header)
        con.execute(f"CREATE TABLE t ({cols_sql}, __row INTEGER)")
        placeholders = ", ".join(["?"] * (len(table.header) + 1))
        con.executemany(f"INSERT INTO t VALUES ({placeholders})", [list(r) + [i + 1] for i, r in enumerate(table.rows)])

        where, params = [], []
        for f in args.get("filters", []):
            col = _quote_ident(_resolve_column(table, f["column"]))
            op, val = f["op"], f["value"]
            if op == "contains":
                where.append(f"lower({col}) LIKE ?")
                params.append(f"%{str(val).lower()}%")
            elif op in ("<", "<=", ">", ">="):
                try:
                    num = float(val)
                except (TypeError, ValueError) as e:
                    raise ToolError(f"operator {op} needs a numeric value, got {val!r}") from e
                where.append(f"TRY_CAST(replace({col}, ',', '') AS DOUBLE) {op} ?")
                params.append(num)
            else:
                # Numeric equality when both sides are numbers, else case-insensitive string match
                try:
                    num = float(val)
                    where.append(f"(TRY_CAST(replace({col}, ',', '') AS DOUBLE) {op} ? )")
                    params.append(num)
                except (TypeError, ValueError):
                    where.append(f"lower(trim({col})) {op} ?")
                    params.append(str(val).lower().strip())

        # Unknown output columns are ignored (all columns returned) rather than failing the lookup
        out_cols = []
        for c in args.get("columns") or []:
            try:
                out_cols.append(_resolve_column(table, c))
            except ToolError:
                continue
        out_cols = list(dict.fromkeys(out_cols)) or table.header
        select_sql = ", ".join(_quote_ident(c) for c in out_cols) + ", __row"
        sql = f"SELECT {select_sql} FROM t"
        if where:
            sql += " WHERE " + " AND ".join(where)
        if args.get("sort_by"):
            sc = _quote_ident(_resolve_column(table, args["sort_by"]))
            direction = "DESC" if args.get("descending") else "ASC"
            sql += f" ORDER BY TRY_CAST(replace({sc}, ',', '') AS DOUBLE) {direction} NULLS LAST, {sc} {direction}"
        else:
            sql += " ORDER BY __row"
        count_sql = "SELECT count(*) FROM t" + (" WHERE " + " AND ".join(where) if where else "")
        total = con.execute(count_sql, params).fetchone()[0]
        sql += " LIMIT ?"
        rows = con.execute(sql, params + [int(args.get("limit", 10))]).fetchall()
        return {
            "file": table.name,
            "matched": int(total),
            "returned": len(rows),
            "rows": [dict(zip(out_cols + ["row_number"], r)) for r in rows],
        }
    finally:
        con.close()


class CsvLookupTool(Tool):
    name = "csv_lookup"
    description = (
        "Exact structured query over the agent's own CSV tables: filters (column, op in = != < <= > >= contains, value), "
        "choose columns, sort, limit (max 50). Use for exact lookups by id/code and numeric comparisons."
    )
    input_model = CsvLookupInput
    output_description = "{file, matched, returned, rows:[{column: value, row_number}]}"
    selection_signals = [
        "look up records in a table by id or code",
        "filter rows by column values",
        "compare values across many rows",
        "find the cheapest or fastest option in tabular data",
        "exact figures from a spreadsheet",
        "look up items by a category or attribute",
    ]
    requirements = {"requires_csv": True}
    timeout_s = 5.0

    def normalize(self, args):
        return normalize_args(args)

    async def run(self, args, ctx):
        table = _resolve_table(ctx.csv_tables, args.get("file"))
        return await asyncio.to_thread(run_query, table, args)
