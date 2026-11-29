# Groundability report

## Exclusions (unsupported, moved to refusal)
- **salary bands for each job grade**: no verified quote and weak retrieval (similarity 0.60, topic words 25%)

## Coverage matrix

| Topic | Leave and Holidays Policy | Travel and Expense Policy | Working Hours and Code of Conduct | Verdict |
|---|---|---|---|---|
| leave entitlements | ■ | □ | □ | supported |
| requesting leave | ■ | □ | □ | supported |
| public holidays | ■ | □ | ◧ | supported |
| business travel | □ | ■ | □ | supported |
| expense claims | □ | ■ | □ | supported |
| working hours | □ | □ | ■ | supported |
| overtime | ◧ | □ | ■ | supported |
| remote work | □ | □ | ■ | supported |
| code of conduct | □ | □ | ■ | supported |
| salary bands for each job grade | ◧ | □ | ◧ | unsupported |
| annual leave entitlement | ■ | □ | ◧ | supported |
| carrying forward leave | ■ | □ | ◧ | supported |

■ verified quote in this document · ◧ relevant passage retrieved, not verified as a full answer · □ nothing relevant

## Topic evidence
- `MA-1` **leave entitlements**: supported — "Full-time employees are entitled to 25 working days of paid annual leave per calendar year." (Leave and Holidays Policy)
- `MA-2` **requesting leave**: supported — "Leave requests are submitted through the HR portal. Requests for more than 3 consecutive days must be submitted at least 14 calendar days in advance. Line managers respond to leave requests within 3 working days." (Leave and Holidays Policy)
- `MA-3` **public holidays**: supported — "Each office observes 10 public holidays per year as published in the local office calendar each December." (Leave and Holidays Policy)
- `MA-4` **business travel**: supported — "All business travel is booked through the Travel Desk at least 10 days before departure. Travel booked later than this requires a written reason from the traveller's manager." (Travel and Expense Policy)
- `MA-5` **expense claims**: supported — "Expense claims are submitted in the expense system within 30 days of the end of the trip. Itemised receipts are required for every expense above EUR 25. Approved claims are reimbursed with the next monthly payroll." (Travel and Expense Policy)
- `MA-6` **working hours**: supported — "The standard working week is 37.5 hours, Monday to Friday. Core hours are 10:00 to 15:00; employees may start work between 07:00 and 10:00." (Working Hours and Code of Conduct)
- `MA-7` **overtime**: supported — "Overtime must be approved in advance by the line manager. Approved overtime on weekdays and Saturdays is paid at 1.5 times the hourly rate. Approved overtime on Sundays and public holidays is paid at 2 times the hourly r
[...truncated 4 chars...]" (Working Hours and Code of Conduct)
- `MA-8` **remote work**: supported — "Employees may work remotely for up to 2 days per week with their manager's agreement." (Working Hours and Code of Conduct)
- `MA-9` **code of conduct**: supported — "Harassment, discrimination or misconduct can be reported to HR or anonymously through the confidential ethics line. Retaliation against anyone who raises a concern in good faith is a disciplinary offence." (Working Hours and Code of Conduct)
- `MA-10` **salary bands for each job grade**: unsupported _no verified quote and weak retrieval (similarity 0.60, topic words 25%)_
- `MA-11` **annual leave entitlement**: supported — "Full-time employees are entitled to 25 working days of paid annual leave per calendar year." (Leave and Holidays Policy)
- `MA-12` **carrying forward leave**: supported — "Employees may carry forward a maximum of 5 days of unused annual leave into the next calendar year." (Leave and Holidays Policy)

## Capabilities
- `CAP-1` cite relevant policy document: partial (no tool match (best 'calculator' 0.58); answerable only from document text)

## Contradictions
- **carrying forward annual leave**
  - Leave and Holidays Policy: "Employees may carry forward a maximum of 5 days of unused annual leave into the next calendar year."
  - Working Hours and Code of Conduct: "Employees may carry forward up to 10 days of unused annual leave into the following year."
  - 5 days vs 10 days.
- **annual leave entitlement**
  - Leave and Holidays Policy: "Full-time employees are entitled to 25 working days of paid annual leave per calendar year."
  - Working Hours and Code of Conduct: "Employees may carry forward up to 10 days of unused annual leave into the following year."
  - 25 days vs 10 days of unused annual leave.

## Risks
- None detected.

## Changes made to requirements
- Moved 'salary bands for each job grade' (MA-10) from must-answer to must-refuse: no supporting passage was found or verified.
- Contradiction on 'carrying forward annual leave' between 'Leave and Holidays Policy' and 'Working Hours and Code of Conduct': added an explicit conflict-handling rule.
- Contradiction on 'annual leave entitlement' between 'Leave and Holidays Policy' and 'Working Hours and Code of Conduct': added an explicit conflict-handling rule.
