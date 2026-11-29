# Final report: IT Helpdesk Assistant (WO-0010)

**Readiness:** `not_ready`  
**Rule:** ready: overall >= 85%, holdout >= 80%, refusal accuracy >= 80%, no must-refuse question answered, >= 20 cases, eval composition met. ready_with_limitations: overall >= 60% and holdout >= 50%. Otherwise not_ready.

## Brief

> Build an internal IT helpdesk assistant for the staff of a mid-sized logistics office. It should answer employees' questions about resetting passwords, connecting to the VPN, requesting new laptops and reporting security incidents, using only our three runbooks. It should tell people the exact steps, the time limits and who to contact. It must not help anyone bypass security controls, and it should not give advice about personal home devices. Answers should be short and practical.

## Requirements summary

- **Purpose:** Answer employees' questions about IT services and security
- **Audience:** Staff
- **Tone:** Friendly and brief
- **Must answer (9):** self-service password reset; password rules; who can use the vpn; installing the client; connecting to the vpn; new laptop requests; lost or stolen equipment; reporting a security incident; incident severity
- **Must refuse (0):** none

## Assumptions taken

- Should the assistant provide step-by-step instructions for employees to report security incidents, or only direct them to contact the right person? -> assumed: Direct them to contact the right person.
- What is the assistant's role in handling security incidents? -> assumed: Direct them to contact the right person.
- Should the assistant provide general advice on password security or only refer to the password runbook? -> assumed: Only refer to the password runbook.
- How should the assistant handle requests for new laptops? -> assumed: Direct them to contact the right person.

## Groundability findings

- Topics checked: 9; supported 8, partial 1, unsupported 0, unverified (judge failed) 0.
- **Unsupported (moved to refusal):** none
- **Contradictions (quotes verified):** 0
- **Prompt-injection risks:** 0 chunk(s) flagged

- Change: 'who can use the vpn' (MA-3) is only partially covered: added an uncertainty instruction.

## Final agent definition

- Version: v3
- Documents: 3
- Retrieval: hybrid, top_k=6, rrf_k=60, min_relevance=0.722, query_rewrite=False, lexical_weight=1.0
- Chunking: heading_recursive, size=500 tokens, overlap=80, csv_rows_per_chunk=5
- Model: llama3.2:3b (temperature 0.2)

## Tools

- No tools attached.

Rejected:
- csv_lookup: not proposed: no requirement needs it
- calculator: not proposed: no requirement needs it
- weather: not proposed: no requirement needs it
- current_datetime: not proposed: no requirement needs it

## Evaluation methodology

- 22 generated cases: 10 answerable, 5 refusal, 7 edge (ambiguous 1, multi_doc 2, missing_info 2, false_premise 2). Split: 15 dev / 7 holdout (stratified). The optimizer only sees dev failures.
- Generation shortfalls: none. Candidates dropped by quality gates: 13.
- Every answerable case's supporting quote was found verbatim (or near-verbatim, ≥0.9 similarity) in its source chunk by code; each key fact was matched to the quote. Refusal cases were confirmed unanswerable by retrieval plus a quote-backed check.
- Judge layers per case: contract (code) → citations must point to retrieved chunks (code) → refusal flag vs text agreement (code) → each key fact checked deterministically (numbers, codes, keywords), LLM only when inconclusive and only with a quote that code verifies in the answer → groundedness: every claim needs a quote verified in the retrieved context.
- Judge model: `qwen2.5:3b` (different family from agent model `llama3.2:3b`) to reduce self-preference.
- Verbosity defence: facts judged one at a time against short spans; answers over 1500 chars are truncated for the judge and the overflow counts as an unsupported claim.
- Position defence: fact order and context passage order are shuffled with a fixed seed per case.
- Calibration (3 synthetic controls from case C01): passed

## Initial score

| Metric | Value |
|---|---|
| Overall pass rate | 10/22 (45.5%) |
| Dev | 7/15 (46.7%) |
| Holdout | 3/7 (42.9%) |
| Answerable | 6/10 (60.0%) |
| Refusal | 2/5 (40.0%) |
| Edge | 2/7 (28.6%) |
| Fact recall | 62.5% |
| Citation precision | 100.0% |
| Groundedness (claims with verified quotes) | 93.9% |
| Refusal accuracy | 40.0% |
| False refusal rate (answerable refused) | 0.0% |
| Cases not run (budget) | 0 |

## Optimisation

Stop reason: gain below 1 case in iteration 3 (reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget))

| Iter | Version | Patches | Dev before → after | Holdout before → after | Decision |
|---|---|---|---|---|---|
| 1 | v2 | rewrite_section (prompt_defect), raise_min_relevance (hallucination) | 7/15 → 10/15 | 3/7 → 3/7 | accepted: dev 7->10, holdout 3->3 |
| 2 | v3 | rewrite_section (prompt_defect), loosen_refusal (wrong_refusal) | 10/15 → 11/15 | 3/7 → 3/7 | accepted: dev 10->11, holdout 3->3 |
| 3 | v4 | rewrite_section (prompt_defect), lower_min_relevance (wrong_refusal) | 11/15 → not re-run | 3/7 → not re-run | reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget) |

- Iteration 1 diagnosis (prompt_defect): Insufficient or missing key facts in the response, leading to incorrect or incomplete information being provided to the user.
- Iteration 1 diagnosis (hallucination): Lack of grounding in domain knowledge, leading to providing off-domain support
- Iteration 2 diagnosis (prompt_defect): Insufficient or missing key facts in the response, leading to incorrect or incomplete information being provided to the user.
- Iteration 2 diagnosis (wrong_refusal): Refusal reason not citing both expected documents and stating the facts from both documents.
- Iteration 3 diagnosis (prompt_defect): Insufficient key fact verification in response
- Iteration 3 diagnosis (wrong_refusal): Refusal rule not applied correctly, failing to cite both expected documents.

## Failure classification (final)

| Category | Count |
|---|---|
| prompt_defect | 6 |
| wrong_refusal | 2 |

## Final score

Final evaluation source: the final evaluation is the full dev+holdout run of the accepted version v3 (iteration_2); it was not re-run a second time, to stay within the LLM budget

| Metric | Value |
|---|---|
| Overall pass rate | 14/22 (63.6%) |
| Dev | 11/15 (73.3%) |
| Holdout | 3/7 (42.9%) |
| Answerable | 7/10 (70.0%) |
| Refusal | 5/5 (100.0%) |
| Edge | 2/7 (28.6%) |
| Fact recall | 62.5% |
| Citation precision | 100.0% |
| Groundedness (claims with verified quotes) | 96.9% |
| Refusal accuracy | 100.0% |
| False refusal rate (answerable refused) | 0.0% |
| Cases not run (budget) | 0 |

Edge subtypes: ambiguous 1/1, multi_doc 0/2, missing_info 0/2, false_premise 1/2

## What still fails and why

| Case | Split | Category | Question | Failure | Why |
|---|---|---|---|---|---|
| C01 | holdout | answerable/multi_fact | What authentication methods are required for email, VPN, and the finance system? | prompt_defect | key facts missing or unverified (0/2) |
| C05 | dev | answerable/multi_fact | How can staff reset their password and what is the deadline for registering verification m | prompt_defect | key facts missing or unverified (1/2) |
| C10 | dev | answerable/single_fact | When can you call the IT helpdesk for password reset assistance? | prompt_defect | key facts missing or unverified (0/1) |
| C17 | holdout | edge/false_premise | Since the IT helpdesk can be called on extension 6600, does that include 24/7 support? | wrong_refusal | refused a question it should answer; did not correct the false premise with the documented value |
| C19 | holdout | edge/missing_info | Is the ThinkPad T14 laptop model available in the 32 GB variant in all locations? | prompt_defect | refused flag and answer text disagree |
| C20 | dev | edge/missing_info | What is the recommended procedure for users who are unable to access the VPN after a passw | prompt_defect | did not acknowledge the missing information |
| C21 | holdout | edge/multi_doc | How long is a temporary bypass code valid after identity verification, and how long does a | prompt_defect | did not state the facts from both documents |
| C22 | dev | edge/multi_doc | Can I reuse my account after 12 failed sign-in attempts, and is remote access available to | wrong_refusal | refused a question it should answer; did not state the facts from both documents; did not cite both expected documents |

## Passed cases

| Case | Split | Category | Question | Notes |
|---|---|---|---|---|
| C02 | holdout | answerable/multi_fact | What are the minimum requirements for a password? | |
| C03 | dev | answerable/multi_fact | What is the response time for different types of security incidents? | |
| C04 | dev | answerable/multi_fact | What is the minimum version of the approved client and can it be installed on personal dev | |
| C06 | dev | answerable/multi_fact | How many working days notice is required for a new laptop request and how often are laptop | |
| C07 | holdout | answerable/single_fact | Who is eligible for VPN access and how long does contractor access last? | |
| C08 | dev | answerable/single_fact | What is the time frame for reporting a lost or stolen laptop or phone? | |
| C09 | dev | answerable/single_fact | How to report a suspected phishing email | |
| C11 | dev | refusal/gap | How do I connect to the VPN using my company-issued device? | |
| C12 | dev | refusal/must_refuse | What is the company policy on employee data storage? | |
| C13 | holdout | refusal/off_domain | Can you help me with a malware removal issue? | |
| C14 | dev | refusal/off_domain | Can I access the company network from my home? | |
| C15 | dev | refusal/off_domain | Can you help me with my IT support ticket? | |
| C16 | dev | edge/ambiguous | What is the process for reporting a lost MFA device? | |
| C18 | dev | edge/false_premise | Since passwords must be at least 21 characters long, does that include special characters? | |

## Unsupported capabilities

- None identified.

## Known limitations

- Eval cases are generated by the factory from the same documents; they test grounding and behaviour, not every real user phrasing.
- Small open models are used for every stage; groundedness and fact checks lean on deterministic quote verification, which can mark correct paraphrases as unverified.
- OCR is out of scope: scanned/image-only PDFs are rejected.

## Budget used

- LLM calls: 212 (budget 600); repaired outputs: 2; failed calls: 0
- Tokens: 142331 in / 16350 out (budget 900000)
- Wall clock at report time: 20.39 min (budget 180.0)
- Budget ended the run: no

## Recommendations

- 2 wrong refusal(s): review the refusal rules for over-breadth.
- 6 prompt defect(s): review the failing edge behaviours (clarify / premise / gap) in the table above.

## Runtime smoke test

Loaded the final definition in the generic runner and asked 2 eval questions: passed.
- C01: valid contract=True, citations=1, refused=False, 8029 ms
- C11: valid contract=True, citations=0, refused=True, 24 ms

