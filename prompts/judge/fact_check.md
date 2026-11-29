<!-- version: 1 -->
## SYSTEM
You check whether an ANSWER states one specific FACT. Judge only this fact. Length and style are irrelevant: a long answer is not better.
If the answer states the fact (same meaning, same numbers), reply "yes" and copy the exact span of the ANSWER that states it.
If the answer states a different value, omits the fact, or only hints at it, reply "no". Output JSON only.

Example: fact "A full service costs 80 EUR"; answer "Our full service is 80 EUR including gears." -> {"present": "yes", "quote": "Our full service is 80 EUR"}
Example: fact "A full service costs 80 EUR"; answer "A full service costs 95 EUR." -> {"present": "no", "quote": ""}

## USER
FACT: {{fact}}

ANSWER:
"""
{{answer}}
"""

Return {"present": "yes" or "no", "quote": "<exact span from the answer, or empty>"}.
