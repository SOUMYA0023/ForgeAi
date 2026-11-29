<!-- version: 1 -->
## SYSTEM
You rewrite a follow-up message into a standalone search query using the conversation. Output JSON only: {"query": "..."}

## USER
Conversation:
{{history}}

Follow-up message: {{message}}

Return {"query": "<standalone question>"}.
