# Groundability report

## Coverage matrix

| Topic | Account and Password Runbook | Hardware Requests and Security Incident Runbook | VPN and Remote Access Runbook | Verdict |
|---|---|---|---|---|
| self-service password reset | ■ | □ | □ | supported |
| password rules | ■ | □ | □ | supported |
| who can use the vpn | ◧ | □ | ◧ | partial |
| installing the client | □ | □ | ■ | supported |
| connecting to the vpn | □ | □ | ■ | supported |
| new laptop requests | □ | ■ | ◧ | supported |
| lost or stolen equipment | ◧ | ■ | □ | supported |
| reporting a security incident | ◧ | ■ | □ | supported |
| incident severity | □ | ■ | □ | supported |

■ verified quote in this document · ◧ relevant passage retrieved, not verified as a full answer · □ nothing relevant

## Topic evidence
- `MA-1` **self-service password reset**: supported — "Staff can reset their own password at the self-service portal (reset.corp.example) after registering two verification methods." (Account and Password Runbook)
- `MA-2` **password rules**: supported — "Passwords must be at least 14 characters long and include at least one number and one symbol." (Account and Password Runbook)
- `MA-3` **who can use the vpn**: partial _retrieval evidence is strong (similarity 0.76, topic words 50%) so the topic stays answerable with a caution_
- `MA-4` **installing the client**: supported — "Installing the client on personal devices is not permitted." (VPN and Remote Access Runbook)
- `MA-5` **connecting to the vpn**: supported — "Open SecureLink, choose the gateway nearest to you (EU-West for Europe, US-East for the Americas), sign in with your network account and approve the MFA prompt. Sessions disconnect after 10 hours and after 30 minutes of 
[...truncated 11 chars...]" (VPN and Remote Access Runbook)
- `MA-6` **new laptop requests**: supported — "New laptops are requested by the line manager through the service portal at least 10 working days before the start date." (Hardware Requests and Security Incident Runbook)
- `MA-7` **lost or stolen equipment**: supported — "Report lost or stolen laptops and phones to the helpdesk immediately and in any case within 2 hours of noticing. The device will be remotely wiped. A police report number is required for stolen devices before a replaceme
[...truncated 13 chars...]" (Hardware Requests and Security Incident Runbook)
- `MA-8` **reporting a security incident**: supported — "Suspected phishing emails must be reported with the Report Phishing button in the mail client, not forwarded. Any suspected malware, data leak or unauthorised access must be reported to the security team at security@corp
[...truncated 177 chars...]" (Hardware Requests and Security Incident Runbook)
- `MA-9` **incident severity**: supported — "Severity 1 incidents (active data breach, ransomware) receive a response within 15 minutes. Severity 2 incidents (single compromised account) receive a response within 1 hour. Severity 3 incidents (suspicious email with 
[...truncated 50 chars...]" (Hardware Requests and Security Incident Runbook)

## Contradictions
- None verified.

## Risks
- None detected.

## Changes made to requirements
- 'who can use the vpn' (MA-3) is only partially covered: added an uncertainty instruction.
