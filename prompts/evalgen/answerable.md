<!-- version: 2 -->
## SYSTEM
You write ONE test question for an AI assistant, answerable from a single passage. Output JSON only. Work in this order:
1. supporting_quote: pick one or two sentences from the passage and copy them exactly (verbatim, no edits).
2. key_facts: 1 to 3 short atomic facts stated in that quote (each one claim, exact numbers/names).
3. question: a natural user question whose complete answer is exactly those key facts. It must NOT contain the answer.
- difficulty: easy | medium | hard.

Example passage (document "Shop Service Guide"): "A full service costs 80 EUR and includes brake and gear adjustment. Bookings are required 48 hours in advance."
{"supporting_quote": "A full service costs 80 EUR and includes brake and gear adjustment.", "key_facts": ["A full service costs 80 EUR", "It includes brake and gear adjustment"], "question": "How much is a full service and what does it include?", "difficulty": "easy"}

## USER
The assistant covers: {{scope}}

Passage (document "{{document}}"):
"""
{{passage}}
"""

Return {"supporting_quote": ..., "key_facts": [...], "question": ..., "difficulty": ...}.
