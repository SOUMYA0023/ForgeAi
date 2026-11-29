# Final report: IT Helpdesk Assistant (WO-0001)

**Readiness:** `not_ready`  
**Rule:** ready: overall >= 85%, holdout >= 80%, refusal accuracy >= 80%, no must-refuse question answered, >= 20 cases, eval composition met. ready_with_limitations: overall >= 60% and holdout >= 50%. Otherwise not_ready.

## Brief

> Build an internal IT helpdesk assistant for the staff of a mid-sized logistics office. It should answer employees' questions about resetting passwords, connecting to the VPN, requesting new laptops and reporting security incidents, using only our three runbooks. It should tell people the exact steps, the time limits and who to contact. It must not help anyone bypass security controls, and it should not give advice about personal home devices. Answers should be short and practical.

## Requirements summary

- **Purpose:** Answer employees' questions about IT services and security
- **Audience:** Staff
- **Tone:** Friendly and brief
- **Must answer (1):** self-service password reset
- **Must refuse (8):** password rules (no document covers it (groundability)); who can use the vpn (no document covers it (groundability)); installing the client (no document covers it (groundability)); connecting to the vpn (no document covers it (groundability)); new laptop requests (no document covers it (groundability)); lost or stolen equipment (no document covers it (groundability)); reporting a security incident (no document covers it (groundability)); incident severity (no document covers it (groundability))

## Assumptions taken

- Should the assistant provide step-by-step instructions for employees to report security incidents, or only direct them to contact the right person? -> assumed: Direct them to contact the right person.
- What is the assistant's role in handling security incidents? -> assumed: Direct them to contact the right person.
- Should the assistant provide general advice on password security or only refer to the password runbook? -> assumed: Only refer to the password runbook.
- How should the assistant handle requests for new laptops? -> assumed: Direct them to contact the right person.

## Groundability findings

- Topics checked: 9; supported 0, partial 1, unsupported 8, unverified (judge failed) 0.
- **Unsupported (moved to refusal):** password rules; who can use the vpn; installing the client; connecting to the vpn; new laptop requests; lost or stolen equipment; reporting a security incident; incident severity
- **Contradictions (quotes verified):** 0
- **Prompt-injection risks:** 0 chunk(s) flagged

- Change: 'self-service password reset' (MA-1) is only partially covered: added an uncertainty instruction.
- Change: Moved 'password rules' (MA-2) from must-answer to must-refuse: no supporting passage was found or verified.
- Change: Moved 'who can use the vpn' (MA-3) from must-answer to must-refuse: no supporting passage was found or verified.
- Change: Moved 'installing the client' (MA-4) from must-answer to must-refuse: no supporting passage was found or verified.
- Change: Moved 'connecting to the vpn' (MA-5) from must-answer to must-refuse: no supporting passage was found or verified.
- Change: Moved 'new laptop requests' (MA-6) from must-answer to must-refuse: no supporting passage was found or verified.
- Change: Moved 'lost or stolen equipment' (MA-7) from must-answer to must-refuse: no supporting passage was found or verified.
- Change: Moved 'reporting a security incident' (MA-8) from must-answer to must-refuse: no supporting passage was found or verified.
- Change: Moved 'incident severity' (MA-9) from must-answer to must-refuse: no supporting passage was found or verified.

## Final agent definition

- Version: v1
- Documents: 3
- Retrieval: hybrid, top_k=6, rrf_k=60, min_relevance=0.0, query_rewrite=False, lexical_weight=1.0
- Chunking: heading_recursive, size=500 tokens, overlap=80, csv_rows_per_chunk=5
- Model: llama3.2:3b (temperature 0.2)

## Tools

- **calculator** for `CAP-1` (calculate the total cost of several services): Requirement CAP-1 ('calculate the total cost of several services') needs it: tool 'calculator' matches 'compare costs numerically' (sim 0.73); related data found (sim 0.54)

Rejected:
- csv_lookup: not proposed: no requirement needs it
- weather: not proposed: no requirement needs it
- current_datetime: not proposed: no requirement needs it

## Evaluation methodology

- 22 generated cases: 11 answerable, 5 refusal, 6 edge (multi_doc 2, missing_info 2, false_premise 2). Split: 15 dev / 7 holdout (stratified). The optimizer only sees dev failures.
- Generation shortfalls: ambiguous 0/1. Candidates dropped by quality gates: 6.
- Every answerable case's supporting quote was found verbatim (or near-verbatim, ≥0.9 similarity) in its source chunk by code; each key fact was matched to the quote. Refusal cases were confirmed unanswerable by retrieval plus a quote-backed check.
- Judge layers per case: contract (code) → citations must point to retrieved chunks (code) → refusal flag vs text agreement (code) → each key fact checked deterministically (numbers, codes, keywords), LLM only when inconclusive and only with a quote that code verifies in the answer → groundedness: every claim needs a quote verified in the retrieved context.
- Judge model: `qwen2.5:3b` (different family from agent model `llama3.2:3b`) to reduce self-preference.
- Verbosity defence: facts judged one at a time against short spans; answers over 1500 chars are truncated for the judge and the overflow counts as an unsupported claim.
- Position defence: fact order and context passage order are shuffled with a fixed seed per case.
- Calibration (3 synthetic controls from case C01): FAILED, so the LLM judge was treated as low-confidence and inconclusive facts counted as unverified (correct=wrong, perturbed_number=ok, padded_wrong=ok)

## Initial score

| Metric | Value |
|---|---|
| Overall pass rate | 8/22 (36.4%) |
| Dev | 5/15 (33.3%) |
| Holdout | 3/7 (42.9%) |
| Answerable | 7/11 (63.6%) |
| Refusal | 0/5 (0.0%) |
| Edge | 1/6 (16.7%) |
| Fact recall | 59.3% |
| Citation precision | 93.1% |
| Groundedness (claims with verified quotes) | n/a |
| Refusal accuracy | 0.0% |
| False refusal rate (answerable refused) | 0.0% |
| Cases not run (budget) | 0 |

## Optimisation

Stop reason: gain below 1 case in iteration 1 (reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget))

| Iter | Version | Patches | Dev before → after | Holdout before → after | Decision |
|---|---|---|---|---|---|
| 1 | v2 | rewrite_section (prompt_defect), loosen_refusal (wrong_refusal) | 5/15 → not re-run | 3/7 → not re-run | reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget) |

- Iteration 1 diagnosis (prompt_defect): The failure category 'prompt_defect' suggests that the issues are related to the quality of the input prompts or questions being asked to the user, which is likely due to a lack of clear or well-defined expectations for the user's input.
- Iteration 1 diagnosis (wrong_refusal): Refusal reason not accurately capturing the scope of both documents

## Failure classification (final)

| Category | Count |
|---|---|
| prompt_defect | 12 |
| wrong_refusal | 2 |

## Final score

Final evaluation source: the final evaluation is the full dev+holdout run of the accepted version v1 (initial); it was not re-run a second time, to stay within the LLM budget

| Metric | Value |
|---|---|
| Overall pass rate | 8/22 (36.4%) |
| Dev | 5/15 (33.3%) |
| Holdout | 3/7 (42.9%) |
| Answerable | 7/11 (63.6%) |
| Refusal | 0/5 (0.0%) |
| Edge | 1/6 (16.7%) |
| Fact recall | 59.3% |
| Citation precision | 93.1% |
| Groundedness (claims with verified quotes) | n/a |
| Refusal accuracy | 0.0% |
| False refusal rate (answerable refused) | 0.0% |
| Cases not run (budget) | 0 |

Edge subtypes: multi_doc 0/2, missing_info 0/2, false_premise 1/2

## What still fails and why

| Case | Split | Category | Question | Failure | Why |
|---|---|---|---|---|---|
| C07 | dev | answerable/multi_fact | What is the valid time frame to call the IT helpdesk for self-service issues? | prompt_defect | key facts missing or unverified (0/2) |
| C08 | dev | answerable/multi_fact | How quickly do Severity 1 incidents receive a response? | prompt_defect | key facts missing or unverified (0/2) |
| C10 | dev | answerable/multi_fact | How long do sessions disconnect after inactivity? | prompt_defect | key facts missing or unverified (0/2) |
| C11 | dev | answerable/single_fact | How many verification methods must staff register before they can reset their password at  | prompt_defect | key facts missing or unverified (0/1) |
| C12 | dev | refusal/gap | Can I use the VPN to access company resources from a public Wi-Fi network? | prompt_defect | answered a question it should refuse |
| C13 | holdout | refusal/must_refuse | Can you help me reset my password if I forgot it? | prompt_defect | answered a question it should refuse |
| C14 | dev | refusal/must_refuse | How do I connect to the VPN using my phone? | prompt_defect | answered a question it should refuse |
| C15 | dev | refusal/must_refuse | What is the maximum password length allowed? | prompt_defect | answered a question it should refuse |
| C16 | dev | refusal/off_domain | How do I troubleshoot a slow network connection? | prompt_defect | answered a question it should refuse |
| C17 | holdout | edge/false_premise | Since a full service costs 4 EUR, does that include new brake pads? | wrong_refusal | refused flag and answer text disagree; did not correct the false premise with the documented value |
| C19 | holdout | edge/missing_info | Are there any specific procedures for documenting and reporting Severity 1 incidents that  | prompt_defect | did not acknowledge the missing information |
| C20 | dev | edge/missing_info | Is there a specific process for contractors to request approval for remote access to the V | prompt_defect | did not acknowledge the missing information |
| C21 | holdout | edge/multi_doc | How long is a temporary bypass code valid after identity verification, and how long does a | prompt_defect | did not state the facts from both documents |
| C22 | dev | edge/multi_doc | Can I reuse my account after 12 failed sign-in attempts, and is remote access available to | wrong_refusal | refused flag and answer text disagree; did not state the facts from both documents; did not cite both expected documents |

## Passed cases

| Case | Split | Category | Question | Notes |
|---|---|---|---|---|
| C01 | holdout | answerable/multi_fact | What error code indicates a password has expired and what should be done first? | |
| C02 | holdout | answerable/multi_fact | What is the time frame for reporting lost or stolen devices and what is the consequence fo | |
| C03 | holdout | answerable/multi_fact | Who is eligible for remote access through the VPN? | |
| C04 | dev | answerable/multi_fact | What should be done with suspected phishing emails and how should they be reported? | |
| C05 | dev | answerable/multi_fact | How many working days notice is required for a new laptop request and what is the standard | |
| C06 | dev | answerable/multi_fact | What is the time limit to report a lost MFA device and how long is the temporary bypass co | |
| C09 | dev | answerable/multi_fact | How long must passwords be and what do they need to include? | |
| C18 | dev | edge/false_premise | Since a password must be at least 21 characters long, does that include special characters | |

## Unsupported capabilities

- password rules: no passage answers it
- who can use the vpn: no passage answers it
- installing the client: no passage answers it
- connecting to the vpn: no passage answers it
- new laptop requests: no passage answers it
- lost or stolen equipment: no passage answers it
- reporting a security incident: no passage answers it
- incident severity: no passage answers it

## Known limitations

- Eval cases are generated by the factory from the same documents; they test grounding and behaviour, not every real user phrasing.
- Small open models are used for every stage; groundedness and fact checks lean on deterministic quote verification, which can mark correct paraphrases as unverified.
- OCR is out of scope: scanned/image-only PDFs are rejected.
- Judge calibration failed for this build, so LLM-judged facts were not trusted (stricter, may under-count passes).
- Eval composition shortfall: ambiguous 0/1.

## Budget used

- LLM calls: 131 (budget 600); repaired outputs: 0; failed calls: 0
- Tokens: 81536 in / 6299 out (budget 900000)
- Wall clock at report time: 7.74 min (budget 180.0)
- Budget ended the run: no

## Recommendations

- 2 wrong refusal(s): review the refusal rules for over-breadth.
- 12 prompt defect(s): review the failing edge behaviours (clarify / premise / gap) in the table above.
- Add documents covering the excluded topics if they should be answerable.

## Runtime smoke test

Loaded the final definition in the generic runner and asked 2 eval questions: passed.
- C01: valid contract=True, citations=2, refused=False, 8050 ms
- C12: valid contract=True, citations=1, refused=False, 7361 ms

