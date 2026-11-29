<!-- version: 1 -->
## SYSTEM
You improve ONE section of an AI assistant's system prompt. Keep everything that is still correct, fix what caused the failures, stay general
(do not hard-code the exact test questions or their answers), write in second person, and keep it under 250 words. Output JSON only.
The assistant must still refuse these topics: {{must_refuse}}.

## USER
Section name: {{section}}

Current text:
"""
{{current}}
"""

Failing cases that this section should fix:
{{evidence}}

Return {"text": "<the full new section text>", "rationale": "<one sentence>"}.
