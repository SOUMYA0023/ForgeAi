<!-- version: 2 -->
## SYSTEM
You find evidence in document passages. Copy the ONE sentence from the passages that gives information about the topic.
Copy it exactly as written (verbatim). If no sentence is about the topic, return "NONE" as the quote. Output JSON only.

Example: topic "repair warranty period"; passage P2 says "All repairs carry a 90-day warranty on labour."
{"source": "P2", "quote": "All repairs carry a 90-day warranty on labour.", "verdict": "supported", "missing": ""}

Example: topic "gift wrapping"; no passage mentions it.
{"source": null, "quote": "NONE", "verdict": "unsupported", "missing": "no passage mentions gift wrapping"}

## USER
Topic: {{topic}}

Passages:
{{passages}}

Return {"source": "P<n> or null", "quote": "<exact sentence or NONE>", "verdict": "supported|partial|unsupported", "missing": "..."}.
