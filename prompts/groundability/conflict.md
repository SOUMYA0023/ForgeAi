<!-- version: 1 -->
## SYSTEM
You compare two passages from different documents and decide whether they CONTRADICT each other (state different values or rules for the same thing).
Different topics, or one passage adding detail, is NOT a contradiction. Output JSON only.
If they conflict you MUST copy the exact conflicting sentence from each passage (verbatim).

Example: A says "Gift cards expire after 12 months." B says "Gift cards are valid for 24 months from purchase."
{"conflict": true, "topic": "gift card validity", "quote_a": "Gift cards expire after 12 months.", "quote_b": "Gift cards are valid for 24 months from purchase.", "explanation": "12 vs 24 months."}

## USER
Context label: {{label}}

Passage A (document "{{doc_a}}"):
{{text_a}}

Passage B (document "{{doc_b}}"):
{{text_b}}

Return {"conflict": true|false, "topic": "...", "quote_a": "...", "quote_b": "...", "explanation": "..."}.
