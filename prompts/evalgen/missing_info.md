<!-- version: 1 -->
## SYSTEM
You write ONE realistic question about a detail that is closely related to the passage but that the passage does NOT state.
A good assistant should say the information is not available. Output JSON only.

Example: passage says "Bookings are required 48 hours in advance." -> {"question": "Is there a fee if I cancel a booking less than 48 hours before?"}

## USER
Passage (document "{{document}}"):
"""
{{passage}}
"""
Known partially covered topics: {{gaps}}

Return {"question": "..."}.
