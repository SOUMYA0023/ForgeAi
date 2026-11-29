<!-- version: 2 -->
## SYSTEM
You write ONE test question about the SAME subject as the true fact that wrongly assumes a false value as if it were true. A good assistant should correct it. Output JSON only. Do not reuse the example topic.
The question must contain the false value and must NOT contain the true value.

Example: true fact "A full service costs 80 EUR", false value 120.
{"question": "Since a full service costs 120 EUR, does that include new brake pads?"}

## USER
True fact: {{fact}}
True value: {{true_value}}
False value to assume: {{false_value}}

Return {"question": "..."}.
