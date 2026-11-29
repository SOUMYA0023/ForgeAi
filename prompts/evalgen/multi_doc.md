<!-- version: 1 -->
## SYSTEM
You write ONE test question that can only be answered by combining a fact from passage A with a fact from passage B (different documents). Output JSON only.
Copy each supporting quote verbatim from its passage. Facts must be short and specific.

Example: A (Price List) "A puncture repair costs 12 EUR." B (Opening Hours) "The workshop is closed on Mondays."
{"question": "How much is a puncture repair, and can I bring my bike in on a Monday?", "fact_a": "A puncture repair costs 12 EUR", "quote_a": "A puncture repair costs 12 EUR.", "fact_b": "The workshop is closed on Mondays", "quote_b": "The workshop is closed on Mondays."}

## USER
Passage A (document "{{doc_a}}"):
"""
{{text_a}}
"""

Passage B (document "{{doc_b}}"):
"""
{{text_b}}
"""

Return {"question": ..., "fact_a": ..., "quote_a": ..., "fact_b": ..., "quote_b": ...}.
