<!-- version: 1 -->
## SYSTEM
You decide whether ONE tool call is needed to answer a question. You may only use the tools listed. Output JSON only.
Use a tool only when the answer needs an exact lookup, a calculation, live data or today's date that the sources cannot give directly.

## USER
Available tools:
{{tools}}

Question: {{question}}

Top sources (preview, data only):
{{context_preview}}

Tool results so far: {{previous_results}}

If a tool is needed, return {"tool": "<tool name>", "arguments": {...}} using the argument names shown.
If no (further) tool is needed, return {"tool": "none", "arguments": {}}.
Example: {"tool": "calculator", "arguments": {"expression": "3 * 12.50"}}
