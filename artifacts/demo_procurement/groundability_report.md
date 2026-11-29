# Groundability report

## Coverage matrix

| Topic | Hellas Spares - Terms of Supply | Nordic Marine Supply - Terms of Supply | Spare Parts Ordering Rules | Spare Parts List | Verdict |
|---|---|---|---|---|---|
| unit prices | □ | □ | □ | ■ | supported |
| lead times | □ | □ | □ | ■ | supported |
| payment terms | ■ | ◧ | □ | □ | supported |
| internal approval rules | □ | □ | ◧ | □ | partial |
| preferred suppliers | □ | □ | ■ | ◧ | supported |
| delivery dates | ◧ | ◧ | □ | □ | partial |
| minimum order quantities | □ | □ | □ | ■ | supported |
| currency exchange rates | □ | □ | □ | ■ | supported |
| expected delivery date of an order placed today | □ | □ | □ | ◧ | partial |
| supplier delivery terms | □ | □ | □ | ◧ | partial |
| supplier warranty terms | □ | □ | □ | ■ | supported |
| supplier payment terms | □ | □ | □ | ■ | supported |

■ verified quote in this document · ◧ relevant passage retrieved, not verified as a full answer · □ nothing relevant

## Topic evidence
- `MA-1` **unit prices**: supported — "unit_price: 1198.12" (Spare Parts List)
- `MA-2` **lead times**: supported — "lead_time_days: 21" (Spare Parts List)
- `MA-3` **payment terms**: supported — "Payment terms are net 45 days from the invoice date. A 2% early-payment discount applies when the invoice is paid within 10 days." (Hellas Spares - Terms of Supply)
- `MA-4` **internal approval rules**: partial _the judge's quote was not found in the passages or is not about the topic; retrieval evidence is strong (similarity 0.66, topic words 33%) so the topic stays answerable with a caution_
- `MA-5` **preferred suppliers**: supported — "Nordic Marine Supply is the preferred supplier for main engine and auxiliary engine parts. Hellas Spares is the preferred supplier for purifier, pump and compressor parts." (Spare Parts Ordering Rules)
- `MA-6` **delivery dates**: partial _the judge's quote was not found in the passages or is not about the topic; retrieval evidence is strong (similarity 0.68, topic words 50%) so the topic stays answerable with a caution_
- `MA-7` **minimum order quantities**: supported — "min_order_qty: 1" (Spare Parts List)
- `MA-8` **currency exchange rates**: supported — "unit_price: 235.68
  currency: EUR" (Spare Parts List)
- `MA-9` **expected delivery date of an order placed today**: partial _answerable through CAP-4 ('calculate the expected delivery date of an order placed today', tool current_datetime; similarity 0.94) rather than document text_
- `MA-10` **supplier delivery terms**: partial _the judge's quote was not found in the passages or is not about the topic; retrieval evidence is strong (similarity 0.69, topic words 67%) so the topic stays answerable with a caution_
- `MA-11` **supplier warranty terms**: supported — "supplier: Nordic Marine Supply" (Spare Parts List)
- `MA-12` **supplier payment terms**: supported — "supplier: Gulf Coast Marine" (Spare Parts List)

## Capabilities
- `CAP-1` calculate order totals: supported (tool 'calculator' matches 'compute totals or sums' (sim 0.82); related data found (sim 0.63))
- `CAP-2` compare unit prices: supported (tool 'calculator' matches 'compare costs numerically' (sim 0.83); related data found (sim 0.66))
- `CAP-3` look up parts by equipment: supported (tool 'csv_lookup' matches 'look up items by a category or attribute' (sim 0.74); related data found (sim 0.70))
- `CAP-4` calculate the expected delivery date of an order placed today: supported (tool 'current_datetime' matches 'expected arrival or completion date from a lead time' (sim 0.78); related data found (sim 0.61))
- `CAP-5` work out a date from a lead time: supported (tool 'current_datetime' matches 'expected arrival or completion date from a lead time' (sim 0.83); related data found (sim 0.52))

## Live / external data
- `LD-1` current date: tool_covered ('current_datetime' matches 'today's date or current time' (sim 0.91))

## Contradictions
- **preferred suppliers for pump parts**
  - Spare Parts Ordering Rules: "Nordic Marine Supply is the preferred supplier for main engine and auxiliary engine parts. Hellas Spares is the preferred supplier for purifier, pump and compressor parts."
  - Spare Parts List: "supplier: Nordic Marine Supply"
  - Nordic Marine Supply is preferred for main engine and auxiliary engine parts, but Hellas Spares is preferred for pump parts.

## Risks
- None detected.

## Changes made to requirements
- 'internal approval rules' (MA-4) is only partially covered: added an uncertainty instruction.
- 'delivery dates' (MA-6) is only partially covered: added an uncertainty instruction.
- 'expected delivery date of an order placed today' (MA-9) is only partially covered: added an uncertainty instruction.
- 'supplier delivery terms' (MA-10) is only partially covered: added an uncertainty instruction.
- Contradiction on 'preferred suppliers for pump parts' between 'Spare Parts Ordering Rules' and 'Spare Parts List': added an explicit conflict-handling rule.
