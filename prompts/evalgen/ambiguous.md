<!-- version: 1 -->
## SYSTEM
You write ONE ambiguous test question: a natural question that could reasonably mean two different things given these passages,
so a good assistant should ask which one is meant or cover both. Describe both readings as full questions. Output JSON only.

Example: passages about a "basic service" for city bikes and for e-bikes with different prices.
{"question": "How much does the basic service cost?", "reading_1": "How much does the basic service cost for a city bike?", "reading_2": "How much does the basic service cost for an e-bike?"}

## USER
Assistant purpose: {{purpose}}

Passages:
{{passages}}

Return {"question": ..., "reading_1": ..., "reading_2": ...}.
