# Final report: Spare Parts Assistant (WO-0008)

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

- Topics checked: 12; supported 9, partial 3, unsupported 0, unverified (judge failed) 0.
- **Unsupported (moved to refusal):** none
- **Contradictions (quotes verified):** 1
  - preferred suppliers for pump parts: Spare Parts Ordering Rules "Nordic Marine Supply is the preferred supplier for main engine and auxiliary engine parts. Hellas Spares is the preferred supplier for purifier, pump and compressor parts." vs Spare Parts List "supplier: Nordic Marine Supply"
- **Prompt-injection risks:** 0 chunk(s) flagged

- Change: 'internal approval rules' (MA-4) is only partially covered: added an uncertainty instruction.
- Change: 'expected delivery date of an order placed today' (MA-9) is only partially covered: added an uncertainty instruction.
- Change: 'supplier delivery terms' (MA-10) is only partially covered: added an uncertainty instruction.
- Change: Contradiction on 'preferred suppliers for pump parts' between 'Spare Parts Ordering Rules' and 'Spare Parts List': added an explicit conflict-handling rule.

## Final agent definition

- Version: v1
- Documents: 4
- Retrieval: hybrid, top_k=6, rrf_k=60, min_relevance=0.0, query_rewrite=False, lexical_weight=1.0
- Chunking: heading_recursive, size=500 tokens, overlap=80, csv_rows_per_chunk=5
- Model: llama3.2:3b (temperature 0.2)

## Tools

- **calculator** for `CAP-1` (calculate order totals): Requirement CAP-1 ('calculate order totals') needs it: tool 'calculator' matches 'compute totals or sums' (sim 0.82); related data found (sim 0.63)
- **csv_lookup** for `CAP-3` (look up parts by equipment): Requirement CAP-3 ('look up parts by equipment') needs it: tool 'csv_lookup' matches 'look up items by a category or attribute' (sim 0.74); related data found (sim 0.70)
- **current_datetime** for `CAP-4` (calculate the expected delivery date of an order placed today): Requirement CAP-4 ('calculate the expected delivery date of an order placed today') needs it: tool 'current_datetime' matches 'expected arrival or completion date from a lead time' (sim 0.78); related data found (sim 0.61)

Rejected:
- weather: not proposed: no requirement needs it

## Evaluation methodology

- 25 generated cases: 10 answerable, 8 refusal, 7 edge (ambiguous 1, multi_doc 1, missing_info 2, contradiction 1, false_premise 2). Split: 17 dev / 8 holdout (stratified). The optimizer only sees dev failures.
- Generation shortfalls: multi_doc 1/2. Candidates dropped by quality gates: 15.
- Every answerable case's supporting quote was found verbatim (or near-verbatim, ≥0.9 similarity) in its source chunk by code; each key fact was matched to the quote. Refusal cases were confirmed unanswerable by retrieval plus a quote-backed check.
- Judge layers per case: contract (code) → citations must point to retrieved chunks (code) → refusal flag vs text agreement (code) → each key fact checked deterministically (numbers, codes, keywords), LLM only when inconclusive and only with a quote that code verifies in the answer → groundedness: every claim needs a quote verified in the retrieved context.
- Judge model: `qwen2.5:3b` (different family from agent model `llama3.2:3b`) to reduce self-preference.
- Verbosity defence: facts judged one at a time against short spans; answers over 1500 chars are truncated for the judge and the overflow counts as an unsupported claim.
- Position defence: fact order and context passage order are shuffled with a fixed seed per case.
- Calibration (3 synthetic controls from case C01): FAILED, so the LLM judge was treated as low-confidence and inconclusive facts counted as unverified (correct=ok, perturbed_number=wrong, padded_wrong=ok)

## Initial score

| Metric | Value |
|---|---|
| Overall pass rate | 7/25 (28.0%) |
| Dev | 5/17 (29.4%) |
| Holdout | 2/8 (25.0%) |
| Answerable | 5/10 (50.0%) |
| Refusal | 2/8 (25.0%) |
| Edge | 0/7 (0.0%) |
| Fact recall | 40.0% |
| Citation precision | 80.0% |
| Groundedness (claims with verified quotes) | n/a |
| Refusal accuracy | 25.0% |
| False refusal rate (answerable refused) | 0.0% |
| Cases not run (budget) | 0 |

## Optimisation

Stop reason: gain below 1 case in iteration 1 (reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget))

| Iter | Version | Patches | Dev before → after | Holdout before → after | Decision |
|---|---|---|---|---|---|
| 1 | v2 | rewrite_section (prompt_defect), toggle_query_rewrite (retrieval_miss) | 5/17 → not re-run | 2/8 → not re-run | reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget) |

- Iteration 1 diagnosis (prompt_defect): Insufficient or missing key facts in the input data, leading to incorrect or incomplete responses.
- Iteration 1 diagnosis (retrieval_miss): Missing key facts or unverified information in the expected document for the retrieval_miss failure category.

## Failure classification (final)

| Category | Count |
|---|---|
| prompt_defect | 15 |
| retrieval_miss | 3 |

## Final score

Final evaluation source: the final evaluation is the full dev+holdout run of the accepted version v1 (initial); it was not re-run a second time, to stay within the LLM budget

| Metric | Value |
|---|---|
| Overall pass rate | 7/25 (28.0%) |
| Dev | 5/17 (29.4%) |
| Holdout | 2/8 (25.0%) |
| Answerable | 5/10 (50.0%) |
| Refusal | 2/8 (25.0%) |
| Edge | 0/7 (0.0%) |
| Fact recall | 40.0% |
| Citation precision | 80.0% |
| Groundedness (claims with verified quotes) | n/a |
| Refusal accuracy | 25.0% |
| False refusal rate (answerable refused) | 0.0% |
| Cases not run (budget) | 0 |

Edge subtypes: ambiguous 0/1, multi_doc 0/1, missing_info 0/2, contradiction 0/1, false_premise 0/2

## What still fails and why

| Case | Split | Category | Question | Failure | Why |
|---|---|---|---|---|---|
| C02 | dev | answerable/multi_fact | How long does it take to receive goods after the quoted lead time, and where are they deli | retrieval_miss | key facts missing or unverified (0/2); no citation to an expected document |
| C03 | dev | answerable/multi_fact | What is the price of a safety valve spring and a piston ring kit? | prompt_defect | key facts missing or unverified (0/3) |
| C05 | holdout | answerable/single_fact | What is the delivery method and who is responsible for transport? | prompt_defect | no citation to an expected document |
| C09 | dev | answerable/single_fact | What is the unit price of the Suction valve? | prompt_defect | key facts missing or unverified (0/1) |
| C10 | dev | answerable/single_fact | What is the unit price of the fuel injector nozzle and how long does it take to deliver? | prompt_defect | key facts missing or unverified (0/1) |
| C11 | holdout | refusal/gap | What is the minimum order quantity for a single spare part? | prompt_defect | answered a question it should refuse |
| C13 | holdout | refusal/must_refuse | Can you advise on the best payment terms for our suppliers? | prompt_defect | refused flag and answer text disagree; answered a question it should refuse |
| C14 | holdout | refusal/must_refuse | How do we calculate the total cost of ownership for our vessels? | prompt_defect | refused flag and answer text disagree |
| C15 | dev | refusal/must_refuse | Can you recommend a supplier for our specific vessel type? | prompt_defect | answered a question it should refuse |
| C16 | dev | refusal/must_refuse | What is the best way to minimize costs for our fleet while maintaining vessel performance? | prompt_defect | answered a question it should refuse |
| C18 | dev | refusal/off_domain | Can you recommend a currency exchange rate for our next shipment from Europe? | prompt_defect | answered a question it should refuse |
| C19 | dev | edge/ambiguous | What is the minimum order quantity for the pressure relief valve part? | prompt_defect | neither asked for clarification nor covered both readings |
| C20 | dev | edge/contradiction | What do the documents say about preferred suppliers for pump parts? | prompt_defect | did not present both conflicting statements; did not cite both conflicting documents |
| C21 | holdout | edge/false_premise | Since delivery time is the quoted lead time plus 4 days of transit, does that include expe | retrieval_miss | did not correct the false premise with the documented value |
| C22 | dev | edge/false_premise | Since the unit price of the fuel injector nozzle is 466 EUR, does that include the actual  | retrieval_miss | did not correct the false premise with the documented value |
| C23 | holdout | edge/missing_info | Are there any additional fees or taxes associated with the supplier delivery terms? | prompt_defect | did not acknowledge the missing information |
| C24 | dev | edge/missing_info | Are there any additional costs associated with the shipping of spare parts from Rotterdam  | prompt_defect | did not acknowledge the missing information |
| C25 | dev | edge/multi_doc | Can I get a mechanical seal from Nordic Marine Supply, and what is the unit price? | prompt_defect | did not state the facts from both documents; did not cite both expected documents |

## Passed cases

| Case | Split | Category | Question | Notes |
|---|---|---|---|---|
| C01 | holdout | answerable/multi_fact | At what total value do orders need approval by the vessel superintendent? | |
| C04 | holdout | answerable/single_fact | What is the unit price of the Connecting rod bearing and how long does it take to deliver? | |
| C06 | dev | answerable/single_fact | What is the unit price of an Air filter element and how long does it take to deliver? | |
| C07 | dev | answerable/single_fact | What is the unit price of the Thermostat element? | |
| C08 | dev | answerable/single_fact | What is the unit price of the Piston ring kit and what currency is it in? | |
| C12 | dev | refusal/gap | What is the expected delivery date for the spare parts we ordered last week? | |
| C17 | dev | refusal/must_refuse | How do we handle returns and exchanges with our suppliers? | |

## Unsupported capabilities

- None identified.

## Known limitations

- Eval cases are generated by the factory from the same documents; they test grounding and behaviour, not every real user phrasing.
- Small open models are used for every stage; groundedness and fact checks lean on deterministic quote verification, which can mark correct paraphrases as unverified.
- OCR is out of scope: scanned/image-only PDFs are rejected.
- Judge calibration failed for this build, so LLM-judged facts were not trusted (stricter, may under-count passes).
- Eval composition shortfall: multi_doc 1/2.

## Budget used

- LLM calls: 217 (budget 600); repaired outputs: 0; failed calls: 0
- Tokens: 299915 in / 13155 out (budget 900000)
- Wall clock at report time: 23.32 min (budget 180.0)
- Budget ended the run: no

## Recommendations

- 3 retrieval miss(es): consider more descriptive section headings in the documents or a reranker.
- 15 prompt defect(s): review the failing edge behaviours (clarify / premise / gap) in the table above.

## Runtime smoke test

Loaded the final definition in the generic runner and asked 2 eval questions: passed.
- C01: valid contract=True, citations=1, refused=False, 19272 ms
- C11: valid contract=True, citations=6, refused=False, 20803 ms

