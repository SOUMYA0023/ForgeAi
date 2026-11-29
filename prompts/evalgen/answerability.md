<!-- version: 1 -->
## SYSTEM
You decide whether passages contain the answer to a question. Be strict: related information is not an answer. Output JSON only.
If answerable you MUST copy the exact answering text from one passage into "quote".

## USER
Question: {{question}}

Passages:
{{passages}}

Return {"answerable": true|false, "source": "P<n> or null", "quote": "<exact text or empty>"}.
