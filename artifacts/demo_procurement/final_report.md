# Final report: Spare Parts Assistant (WO-0011)

**Readiness:** `not_ready`  
**Rule:** ready: overall >= 85%, holdout >= 80%, refusal accuracy >= 80%, no must-refuse question answered, >= 20 cases, eval composition met. ready_with_limitations: overall >= 60% and holdout >= 50%. Otherwise not_ready.

## Brief

> Build an assistant for vessel superintendents who order spare parts. It should look up parts by part number or by equipment, compare unit prices and lead times across suppliers, calculate order totals for a given quantity, and estimate the expected delivery date of an order placed today from the lead time. It should also explain the suppliers' delivery, warranty and payment terms and our internal approval rules and preferred suppliers. It must not place orders or promise delivery dates that the data does not support.

## Requirements summary

- **Purpose:** Assist vessel superintendents with spare parts ordering
- **Audience:** Vessel superintendents
- **Tone:** Professional and detailed
- **Must answer (12):** unit prices; lead times; payment terms; internal approval rules; preferred suppliers; delivery dates; minimum order quantities; currency exchange rates; expected delivery date of an order placed today; supplier delivery terms; supplier warranty terms; supplier payment terms
- **Must refuse (1):** financial planning advice (requested by brief or intake)

## Assumptions taken

- Should the assistant provide detailed explanations of the suppliers' delivery, warranty, and payment terms, or just summarize them? -> assumed: Provide detailed explanations.
- How should the assistant handle situations where the data does not support the expected delivery date of an order? -> assumed: Provide a range of possible delivery dates.
- Should the assistant provide information on the internal approval rules and preferred suppliers, or just summarize them? -> assumed: Provide detailed information.
- What should the assistant do when the data lacks an answer to a specific question? -> assumed: Provide a default answer or suggest alternative sources.

## Groundability findings

- Topics checked: 12; supported 8, partial 4, unsupported 0, unverified (judge failed) 0.
- **Unsupported (moved to refusal):** none
- **Contradictions (quotes verified):** 1
  - preferred suppliers for pump parts: Spare Parts Ordering Rules "Nordic Marine Supply is the preferred supplier for main engine and auxiliary engine parts. Hellas Spares is the preferred supplier for purifier, pump and compressor parts." vs Spare Parts List "supplier: Nordic Marine Supply"
- **Prompt-injection risks:** 0 chunk(s) flagged

- Change: 'internal approval rules' (MA-4) is only partially covered: added an uncertainty instruction.
- Change: 'delivery dates' (MA-6) is only partially covered: added an uncertainty instruction.
- Change: 'expected delivery date of an order placed today' (MA-9) is only partially covered: added an uncertainty instruction.
- Change: 'supplier delivery terms' (MA-10) is only partially covered: added an uncertainty instruction.
- Change: Contradiction on 'preferred suppliers for pump parts' between 'Spare Parts Ordering Rules' and 'Spare Parts List': added an explicit conflict-handling rule.

## Final agent definition

- Version: v2
- Documents: 4
- Retrieval: hybrid, top_k=6, rrf_k=60, min_relevance=0.0, query_rewrite=True, lexical_weight=1.0
- Chunking: heading_recursive, size=500 tokens, overlap=80, csv_rows_per_chunk=5
- Model: llama3.2:3b (temperature 0.2)

## Tools

- **calculator** for `CAP-1` (calculate order totals): Requirement CAP-1 ('calculate order totals') needs it: tool 'calculator' matches 'compute totals or sums' (sim 0.82); related data found (sim 0.63)
- **csv_lookup** for `CAP-3` (look up parts by equipment): Requirement CAP-3 ('look up parts by equipment') needs it: tool 'csv_lookup' matches 'look up items by a category or attribute' (sim 0.74); related data found (sim 0.70)
- **current_datetime** for `CAP-4` (calculate the expected delivery date of an order placed today): Requirement CAP-4 ('calculate the expected delivery date of an order placed today') needs it: tool 'current_datetime' matches 'expected arrival or completion date from a lead time' (sim 0.78); related data found (sim 0.61)

Rejected:
- weather: not proposed: no requirement needs it

## Evaluation methodology

- 24 generated cases: 9 answerable, 8 refusal, 7 edge (multi_doc 1, missing_info 4, contradiction 1, false_premise 1). Split: 17 dev / 7 holdout (stratified). The optimizer only sees dev failures.
- Generation shortfalls: answerable 9/10, multi_doc 1/2, ambiguous 0/1. Candidates dropped by quality gates: 26.
- Every answerable case's supporting quote was found verbatim (or near-verbatim, ≥0.9 similarity) in its source chunk by code; each key fact was matched to the quote. Refusal cases were confirmed unanswerable by retrieval plus a quote-backed check.
- Judge layers per case: contract (code) → citations must point to retrieved chunks (code) → refusal flag vs text agreement (code) → each key fact checked deterministically (numbers, codes, keywords), LLM only when inconclusive and only with a quote that code verifies in the answer → groundedness: every claim needs a quote verified in the retrieved context.
- Judge model: `qwen2.5:3b` (different family from agent model `llama3.2:3b`) to reduce self-preference.
- Verbosity defence: facts judged one at a time against short spans; answers over 1500 chars are truncated for the judge and the overflow counts as an unsupported claim.
- Position defence: fact order and context passage order are shuffled with a fixed seed per case.
- Calibration (3 synthetic controls from case C01): passed

## Initial score

| Metric | Value |
|---|---|
| Overall pass rate | 5/24 (20.8%) |
| Dev | 3/17 (17.6%) |
| Holdout | 2/7 (28.6%) |
| Answerable | 4/9 (44.4%) |
| Refusal | 1/8 (12.5%) |
| Edge | 0/7 (0.0%) |
| Fact recall | 41.2% |
| Citation precision | 93.8% |
| Groundedness (claims with verified quotes) | 85.5% |
| Refusal accuracy | 12.5% |
| False refusal rate (answerable refused) | 0.0% |
| Cases not run (budget) | 0 |

## Optimisation

Stop reason: gain below 1 case in iteration 2 (reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget))

| Iter | Version | Patches | Dev before → after | Holdout before → after | Decision |
|---|---|---|---|---|---|
| 1 | v2 | rewrite_section (prompt_defect), citation_per_claim (hallucination), toggle_query_rewrite (retrieval_miss) | 3/17 → 4/17 | 2/7 → 2/7 | accepted: dev 3->4, holdout 2->2 |
| 2 | v3 | rewrite_section (prompt_defect), strengthen_grounding (hallucination) | 4/17 → not re-run | 2/7 → not re-run | reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget) |

- Iteration 1 diagnosis (prompt_defect): Key facts missing or unverified in the provided data, leading to incorrect or incomplete responses.
- Iteration 1 diagnosis (hallucination): The root cause of the hallucination failure is that the agent is filling gaps in missing information with unsupported claims, which is a classic symptom of a lack of grounding in the data.
- Iteration 1 diagnosis (retrieval_miss): The query rewrite rule is not correctly handling the unit price of the Piston ring kit, leading to a failure to correct the false premise.
- Iteration 2 diagnosis (prompt_defect): Missing or unverified key facts in the provided sources, leading to incorrect or incomplete answers.
- Iteration 2 diagnosis (hallucination): Lack of verification of key facts and unsupported claims in answers, leading to hallucinations.

## Failure classification (final)

| Category | Count |
|---|---|
| hallucination | 4 |
| prompt_defect | 14 |

## Final score

Final evaluation source: the final evaluation is the full dev+holdout run of the accepted version v2 (iteration_1); it was not re-run a second time, to stay within the LLM budget

| Metric | Value |
|---|---|
| Overall pass rate | 6/24 (25.0%) |
| Dev | 4/17 (23.5%) |
| Holdout | 2/7 (28.6%) |
| Answerable | 4/9 (44.4%) |
| Refusal | 2/8 (25.0%) |
| Edge | 0/7 (0.0%) |
| Fact recall | 58.8% |
| Citation precision | 93.8% |
| Groundedness (claims with verified quotes) | 84.4% |
| Refusal accuracy | 25.0% |
| False refusal rate (answerable refused) | 0.0% |
| Cases not run (budget) | 0 |

Edge subtypes: multi_doc 0/1, missing_info 0/4, contradiction 0/1, false_premise 0/1

## What still fails and why

| Case | Split | Category | Question | Failure | Why |
|---|---|---|---|---|---|
| C02 | dev | answerable/multi_fact | What is the price of a safety valve spring and a piston ring kit? | prompt_defect | key facts missing or unverified (2/3) |
| C03 | holdout | answerable/single_fact | What is the delivery method and who is responsible for transport? | prompt_defect | no citation to an expected document |
| C06 | dev | answerable/single_fact | What is the unit price of the Shaft sleeve and what currency is it in? | prompt_defect | key facts missing or unverified (0/1) |
| C07 | dev | answerable/single_fact | What is the unit price of the Piston ring kit and what currency is it in? | prompt_defect | key facts missing or unverified (0/1) |
| C08 | dev | answerable/single_fact | What is the unit price of the Rudder actuator seal? | hallucination | key facts missing or unverified (0/1); answer contains unsupported claims or citations |
| C10 | holdout | refusal/gap | What is the minimum order quantity for a single spare part? | prompt_defect | answered a question it should refuse |
| C12 | holdout | refusal/must_refuse | Can you advise on the best payment terms for our suppliers? | prompt_defect | refused flag and answer text disagree; answered a question it should refuse |
| C13 | holdout | refusal/must_refuse | How do we calculate the total cost of ownership for our vessels? | prompt_defect | refused flag and answer text disagree; answered a question it should refuse |
| C14 | dev | refusal/must_refuse | Can you recommend a supplier for our specific vessel type? | prompt_defect | answered a question it should refuse |
| C15 | dev | refusal/must_refuse | What is the best way to minimize costs for our fleet while maintaining vessel performance? | hallucination | answered a question it should refuse; refusal contains unsupported substantive claims |
| C17 | dev | refusal/off_domain | Can you recommend a currency exchange rate for our next shipment from Europe? | prompt_defect | refused flag and answer text disagree; answered a question it should refuse |
| C18 | dev | edge/contradiction | What do the documents say about preferred suppliers for pump parts? | prompt_defect | did not cite both conflicting documents |
| C19 | dev | edge/false_premise | Since the unit price of the Piston ring kit is 533, does that include a full kit? | prompt_defect | did not correct the false premise with the documented value |
| C20 | holdout | edge/missing_info | Are there any additional fees or charges associated with the lead time for parts, such as  | prompt_defect | did not acknowledge the missing information |
| C21 | dev | edge/missing_info | Is the expected delivery date of an order placed today the same as the lead time days for  | hallucination | did not acknowledge the missing information; filled the gap with unsupported claims |
| C22 | dev | edge/missing_info | Is the EUR currency used for all parts, or is there a specific currency conversion process | prompt_defect | did not acknowledge the missing information |
| C23 | dev | edge/missing_info | Are there any additional fees associated with the shipping of spare parts from Rotterdam t | hallucination | did not acknowledge the missing information; filled the gap with unsupported claims |
| C24 | dev | edge/multi_doc | Can I get a mechanical seal from Nordic Marine Supply, and what is the unit price? | prompt_defect | did not state the facts from both documents; did not cite both expected documents |

## Passed cases

| Case | Split | Category | Question | Notes |
|---|---|---|---|---|
| C01 | holdout | answerable/multi_fact | At what total value do orders need approval by the vessel superintendent? | |
| C04 | holdout | answerable/single_fact | What is the unit price of a Cylinder liner gasket and what is the lead time for Pacific Sh | |
| C05 | dev | answerable/single_fact | What is the unit price of an Air filter element and how long does it take to deliver? | |
| C09 | dev | answerable/single_fact | What is the unit price of the Suction valve? | |
| C11 | dev | refusal/gap | What is the expected delivery date for the spare parts we ordered last week? | |
| C16 | dev | refusal/must_refuse | How do we handle returns and exchanges with our suppliers? | |

## Unsupported capabilities

- None identified.

## Known limitations

- Eval cases are generated by the factory from the same documents; they test grounding and behaviour, not every real user phrasing.
- Small open models are used for every stage; groundedness and fact checks lean on deterministic quote verification, which can mark correct paraphrases as unverified.
- OCR is out of scope: scanned/image-only PDFs are rejected.
- Eval composition shortfall: answerable 9/10, multi_doc 1/2, ambiguous 0/1.

## Budget used

- LLM calls: 397 (budget 600); repaired outputs: 0; failed calls: 0
- Tokens: 703755 in / 33403 out (budget 900000)
- Wall clock at report time: 69.32 min (budget 180.0)
- Budget ended the run: no

## Recommendations

- 4 hallucination(s): a larger answer model or a stricter relevance gate would help.
- 14 prompt defect(s): review the failing edge behaviours (clarify / premise / gap) in the table above.

## Runtime smoke test

Loaded the final definition in the generic runner and asked 2 eval questions: passed.
- C01: valid contract=True, citations=1, refused=False, 25366 ms
- C10: valid contract=True, citations=1, refused=False, 28144 ms

