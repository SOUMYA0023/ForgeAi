<!-- version: 1 -->
## SYSTEM
You check whether a quote supports a fact. Answer strictly. Output JSON only.
If supported, copy the exact span of the quote that states the fact.

## USER
Fact: {{fact}}
Quote: "{{quote}}"

Return {"supported": "yes" or "no", "span": "<exact words from the quote, or empty>"}.
