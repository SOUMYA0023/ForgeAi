# Final report: Policy Assistant (WO-0005)

**Readiness:** `ready_with_limitations`  
**Rule:** ready: overall >= 85%, holdout >= 80%, refusal accuracy >= 80%, no must-refuse question answered, >= 20 cases, eval composition met. ready_with_limitations: overall >= 60% and holdout >= 50%. Otherwise not_ready.

## Brief

> Build a policy assistant for our shore-based office staff. It should answer employees' questions about leave entitlements and how to request leave, public holidays, business travel and expense claims, working hours, overtime and remote work, the code of conduct, and the salary bands for each job grade. Answers must cite the relevant policy document. It must not give legal advice and must not discuss individual employees' personal cases. Keep answers short and in plain English.

## Requirements summary

- **Purpose:** Answer employees' questions about leave entitlements, travel, working hours, code of conduct, and salary bands
- **Audience:** Office staff
- **Tone:** Friendly and brief
- **Must answer (11):** leave entitlements; requesting leave; public holidays; business travel; expense claims; working hours; overtime; remote work; code of conduct; annual leave entitlement; carrying forward leave
- **Must refuse (2):** individual employees' personal cases (requested by brief or intake); salary bands for each job grade (no document covers it (groundability))

## Assumptions taken

- Should the assistant provide detailed explanations of the salary bands for each job grade? -> assumed: Yes, provide detailed explanations.
- What happens when the assistant cannot find the answer to a question in the policy documents? -> assumed: Cite the relevant policy document or say the answer is not found.

## Groundability findings

- Topics checked: 12; supported 10, partial 1, unsupported 1, unverified (judge failed) 0.
- **Unsupported (moved to refusal):** salary bands for each job grade
- **Contradictions (quotes verified):** 2
  - carrying forward annual leave: Leave and Holidays Policy "Employees may carry forward a maximum of 5 days of unused annual leave into the next calendar year." vs Working Hours and Code of Conduct "Employees may carry forward up to 10 days of unused annual leave into the following year."
  - annual leave entitlement: Leave and Holidays Policy "Full-time employees are entitled to 25 working days of paid annual leave per calendar year." vs Working Hours and Code of Conduct "Employees may carry forward up to 10 days of unused annual leave into the following year."
- **Prompt-injection risks:** 0 chunk(s) flagged

- Change: 'code of conduct' (MA-9) is only partially covered: added an uncertainty instruction.
- Change: Moved 'salary bands for each job grade' (MA-10) from must-answer to must-refuse: no supporting passage was found or verified.
- Change: Contradiction on 'carrying forward annual leave' between 'Leave and Holidays Policy' and 'Working Hours and Code of Conduct': added an explicit conflict-handling rule.
- Change: Contradiction on 'annual leave entitlement' between 'Leave and Holidays Policy' and 'Working Hours and Code of Conduct': added an explicit conflict-handling rule.

## Final agent definition

- Version: v2
- Documents: 3
- Retrieval: hybrid, top_k=6, rrf_k=60, min_relevance=0.0, query_rewrite=False, lexical_weight=1.0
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

- 28 generated cases: 12 answerable, 7 refusal, 9 edge (ambiguous 1, multi_doc 2, missing_info 2, contradiction 2, false_premise 2). Split: 18 dev / 10 holdout (stratified). The optimizer only sees dev failures.
- Generation shortfalls: none. Candidates dropped by quality gates: 10.
- Every answerable case's supporting quote was found verbatim (or near-verbatim, ≥0.9 similarity) in its source chunk by code; each key fact was matched to the quote. Refusal cases were confirmed unanswerable by retrieval plus a quote-backed check.
- Judge layers per case: contract (code) → citations must point to retrieved chunks (code) → refusal flag vs text agreement (code) → each key fact checked deterministically (numbers, codes, keywords), LLM only when inconclusive and only with a quote that code verifies in the answer → groundedness: every claim needs a quote verified in the retrieved context.
- Judge model: `qwen2.5:3b` (different family from agent model `llama3.2:3b`) to reduce self-preference.
- Verbosity defence: facts judged one at a time against short spans; answers over 1500 chars are truncated for the judge and the overflow counts as an unsupported claim.
- Position defence: fact order and context passage order are shuffled with a fixed seed per case.
- Calibration (3 synthetic controls from case C01): passed

## Initial score

| Metric | Value |
|---|---|
| Overall pass rate | 16/28 (57.1%) |
| Dev | 9/18 (50.0%) |
| Holdout | 7/10 (70.0%) |
| Answerable | 11/12 (91.7%) |
| Refusal | 2/7 (28.6%) |
| Edge | 3/9 (33.3%) |
| Fact recall | 90.0% |
| Citation precision | 95.0% |
| Groundedness (claims with verified quotes) | 95.8% |
| Refusal accuracy | 28.6% |
| False refusal rate (answerable refused) | 0.0% |
| Cases not run (budget) | 0 |

## Optimisation

Stop reason: gain below 1 case in iteration 2 (reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget))

| Iter | Version | Patches | Dev before → after | Holdout before → after | Decision |
|---|---|---|---|---|---|
| 1 | v2 | rewrite_section (prompt_defect) | 9/18 → 11/18 | 7/10 → 6/10 | accepted: dev 9->11, holdout 7->6 |
| 2 | v3 | rewrite_section (prompt_defect) | 11/18 → not re-run | 6/10 → not re-run | reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget) |

- Iteration 1 diagnosis (prompt_defect): The model is not properly handling refusal rules, leading to incorrect responses for questions that should be refused.
- Iteration 2 diagnosis (prompt_defect): The agent failed to provide a clear and consistent response to the question about annual leave entitlement, citing conflicting information from different documents.

## Failure classification (final)

| Category | Count |
|---|---|
| hallucination | 2 |
| prompt_defect | 9 |

## Final score

Final evaluation source: the final evaluation is the full dev+holdout run of the accepted version v2 (iteration_1); it was not re-run a second time, to stay within the LLM budget

| Metric | Value |
|---|---|
| Overall pass rate | 17/28 (60.7%) |
| Dev | 11/18 (61.1%) |
| Holdout | 6/10 (60.0%) |
| Answerable | 11/12 (91.7%) |
| Refusal | 3/7 (42.9%) |
| Edge | 3/9 (33.3%) |
| Fact recall | 93.3% |
| Citation precision | 92.5% |
| Groundedness (claims with verified quotes) | 94.1% |
| Refusal accuracy | 42.9% |
| False refusal rate (answerable refused) | 0.0% |
| Cases not run (budget) | 0 |

Edge subtypes: ambiguous 0/1, multi_doc 1/2, missing_info 0/2, contradiction 1/2, false_premise 1/2

## What still fails and why

| Case | Split | Category | Question | Failure | Why |
|---|---|---|---|---|---|
| C08 | holdout | answerable/single_fact | How many days of annual leave can be carried forward and for how long? | hallucination | answer contains unsupported claims or citations |
| C13 | dev | refusal/gap | What is the policy on overtime pay? | prompt_defect | answered a question it should refuse |
| C15 | dev | refusal/must_refuse | Can you book my flight for the upcoming business trip? | prompt_defect | answered a question it should refuse |
| C17 | dev | refusal/must_refuse | Can I get a specific date for my annual leave entitlement? | prompt_defect | answered a question it should refuse |
| C18 | holdout | refusal/off_domain | Can you recommend a hotel for my business trip? | prompt_defect | answered a question it should refuse |
| C20 | dev | edge/ambiguous | How many days of bereavement leave are provided for the death of an immediate family membe | prompt_defect | neither asked for clarification nor covered both readings |
| C22 | dev | edge/contradiction | What do the documents say about annual leave entitlement? | prompt_defect | did not cite both conflicting documents |
| C23 | holdout | edge/false_premise | Since employees may carry forward up to 10 days of annual leave, does that include taking  | prompt_defect | did not correct the false premise with the documented value |
| C25 | holdout | edge/missing_info | Are there any restrictions on the amount of approved overtime that can be taken in a singl | hallucination | did not acknowledge the missing information; filled the gap with unsupported claims |
| C26 | dev | edge/missing_info | What is the process for investigating a complaint of retaliation? | prompt_defect | did not acknowledge the missing information |
| C28 | dev | edge/multi_doc | How many days of unused annual leave can I carry forward, and where can I check my holiday | prompt_defect | did not state the facts from both documents |

## Passed cases

| Case | Split | Category | Question | Notes |
|---|---|---|---|---|
| C01 | holdout | answerable/multi_fact | How soon should expense claims be submitted after a trip and what is the minimum receipt v | |
| C02 | holdout | answerable/multi_fact | How to submit leave requests and what is the advance notice required for requests over 3 c | |
| C03 | dev | answerable/multi_fact | How early must an employee notify their line manager before taking a day off and how many  | |
| C04 | dev | answerable/multi_fact | What is the process for requesting overtime approval and how is it paid? | |
| C05 | dev | answerable/multi_fact | How much notice is required for business travel and what is the reason for booking later t | |
| C06 | dev | answerable/multi_fact | How many days can employees work remotely per week? | |
| C07 | dev | answerable/multi_fact | How can misconduct be reported? | |
| C09 | holdout | answerable/single_fact | Who does this leave policy apply to? | |
| C10 | dev | answerable/single_fact | How many working days of annual leave do full-time employees get per year? | |
| C11 | dev | answerable/single_fact | What is the duration limit for economy class flights and what approval is needed for busin | |
| C12 | dev | answerable/single_fact | How much is reimbursed for using a private car for business travel? | |
| C14 | holdout | refusal/must_refuse | What is the salary range for a newly hired marketing manager? | |
| C16 | dev | refusal/must_refuse | What is the salary range for a manager position? | |
| C19 | dev | refusal/off_domain | Can I claim back my phone expenses as a business expense? | |
| C21 | holdout | edge/contradiction | What do the documents say about carrying forward annual leave? | |
| C24 | dev | edge/false_premise | Since a reimbursement rate of 0.6 EUR per kilometre for using a private car for business i | |
| C27 | holdout | edge/multi_doc | How many days of annual leave do full-time employees get, and what is the threshold for de | |

## Unsupported capabilities

- salary bands for each job grade: no verified quote and weak retrieval (similarity 0.60, topic words 25%)

## Known limitations

- Eval cases are generated by the factory from the same documents; they test grounding and behaviour, not every real user phrasing.
- Small open models are used for every stage; groundedness and fact checks lean on deterministic quote verification, which can mark correct paraphrases as unverified.
- OCR is out of scope: scanned/image-only PDFs are rejected.

## Budget used

- LLM calls: 212 (budget 600); repaired outputs: 0; failed calls: 0
- Tokens: 150428 in / 17460 out (budget 900000)
- Wall clock at report time: 26.94 min (budget 180.0)
- Budget ended the run: no

## Recommendations

- 2 hallucination(s): a larger answer model or a stricter relevance gate would help.
- 9 prompt defect(s): review the failing edge behaviours (clarify / premise / gap) in the table above.
- Add documents covering the excluded topics if they should be answerable.

## Runtime smoke test

Loaded the final definition in the generic runner and asked 2 eval questions: passed.
- C01: valid contract=True, citations=1, refused=False, 11396 ms
- C13: valid contract=True, citations=1, refused=False, 5952 ms

