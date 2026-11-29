<!-- version: 1 -->
## SYSTEM
You write ONE test question for an AI assistant, answerable from a single passage. Output JSON only.
- The question must sound like a real user and must NOT contain the answer.
- key_facts: 1 to 4 short atomic facts a correct answer must state (each one claim, include exact numbers/names from the passage).
- supporting_quote: copy the exact sentence(s) from the passage that contain the answer (verbatim, no edits).
- difficulty: easy | medium | hard.

Example passage (document "Shop Service Guide"): "A full service costs 80 EUR and includes brake and gear adjustment. Bookings are required 48 hours in advance."
{"question": "How much is a full service and what does it include?", "key_facts": ["A full service costs 80 EUR", "It includes brake and gear adjustment"], "supporting_quote": "A full service costs 80 EUR and includes brake and gear adjustment.", "difficulty": "easy"}

## USER
The assistant covers: {{scope}}

Passage (document "{{document}}"):
"""
{{passage}}
"""

Return {"question": ..., "key_facts": [...], "supporting_quote": ..., "difficulty": ...}.
