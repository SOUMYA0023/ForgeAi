# Final report: Spare Parts Assistant (WO-0007)

**Readiness:** `not_ready`  
**Rule:** ready: overall >= 85%, holdout >= 80%, refusal accuracy >= 80%, no must-refuse question answered, >= 20 cases, eval composition met. ready_with_limitations: overall >= 60% and holdout >= 50%. Otherwise not_ready.

## Brief

> Build an assistant for vessel superintendents who order spare parts. It should look up parts by part number or by equipment, compare unit prices and lead times across suppliers, calculate order totals for a given quantity, and estimate the expected delivery date of an order placed today from the lead time. It should also explain the suppliers' delivery, warranty and payment terms and our internal approval rules and preferred suppliers. It must not place orders or promise delivery dates that the data does not support.

## Requirements summary

- **Purpose:** Assist vessel superintendents with spare parts ordering
- **Audience:** Vessel superintendents
- **Tone:** Friendly and informative
- **Must answer (7):** unit prices; lead times; delivery terms; payment terms; approval rules; preferred suppliers; minimum order quantity
- **Must refuse (1):** sensitive personal data (requested by brief or intake)

## Assumptions taken

- Should the assistant provide detailed explanations of the suppliers' delivery, warranty, and payment terms, or just summarize them? -> assumed: Provide detailed explanations.
- How should the assistant handle situations where the data does not support the expected delivery date of an order? -> assumed: Provide a range of possible delivery dates.
- Should the assistant prioritize comparing unit prices or lead times when evaluating suppliers? -> assumed: Compare unit prices.
- How should the assistant handle situations where the Spare Parts List is incomplete or missing data? -> assumed: Skip incomplete or missing data.

## Groundability findings

- Topics checked: 7; supported 7, partial 0, unsupported 0, unverified (judge failed) 0.
- **Unsupported (moved to refusal):** none
- **Contradictions (quotes verified):** 1
  - preferred suppliers for pump parts: Spare Parts Ordering Rules "Nordic Marine Supply is the preferred supplier for main engine and auxiliary engine parts. Hellas Spares is the preferred supplier for purifier, pump and compressor parts." vs Spare Parts List "supplier: Nordic Marine Supply"
- **Prompt-injection risks:** 0 chunk(s) flagged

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
- **current_datetime** for `CAP-4` (estimate expected delivery date): Requirement CAP-4 ('estimate expected delivery date') needs it: tool 'current_datetime' matches 'expected arrival or completion date from a lead time' (sim 0.81); related data found (sim 0.65)

Rejected:
- weather: not proposed: no requirement needs it

## Evaluation methodology

- 23 generated cases: 8 answerable, 8 refusal, 7 edge (ambiguous 1, multi_doc 1, missing_info 2, contradiction 1, false_premise 2). Split: 16 dev / 7 holdout (stratified). The optimizer only sees dev failures.
- Generation shortfalls: answerable 8/10, multi_doc 1/2. Candidates dropped by quality gates: 21.
- Every answerable case's supporting quote was found verbatim (or near-verbatim, ≥0.9 similarity) in its source chunk by code; each key fact was matched to the quote. Refusal cases were confirmed unanswerable by retrieval plus a quote-backed check.
- Judge layers per case: contract (code) → citations must point to retrieved chunks (code) → refusal flag vs text agreement (code) → each key fact checked deterministically (numbers, codes, keywords), LLM only when inconclusive and only with a quote that code verifies in the answer → groundedness: every claim needs a quote verified in the retrieved context.
- Judge model: `qwen2.5:3b` (different family from agent model `llama3.2:3b`) to reduce self-preference.
- Verbosity defence: facts judged one at a time against short spans; answers over 1500 chars are truncated for the judge and the overflow counts as an unsupported claim.
- Position defence: fact order and context passage order are shuffled with a fixed seed per case.
- Calibration (3 synthetic controls from case C01): FAILED, so the LLM judge was treated as low-confidence and inconclusive facts counted as unverified (correct=ok, perturbed_number=wrong, padded_wrong=ok)

## Initial score

| Metric | Value |
|---|---|
| Overall pass rate | 9/23 (39.1%) |
| Dev | 6/16 (37.5%) |
| Holdout | 3/7 (42.9%) |
| Answerable | 3/8 (37.5%) |
| Refusal | 6/8 (75.0%) |
| Edge | 0/7 (0.0%) |
| Fact recall | 41.2% |
| Citation precision | 76.9% |
| Groundedness (claims with verified quotes) | n/a |
| Refusal accuracy | 75.0% |
| False refusal rate (answerable refused) | 12.5% |
| Cases not run (budget) | 0 |

## Optimisation

Stop reason: gain below 1 case in iteration 1 (reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget))

| Iter | Version | Patches | Dev before → after | Holdout before → after | Decision |
|---|---|---|---|---|---|
| 1 | v2 | rewrite_section (prompt_defect), loosen_refusal (wrong_refusal) | 6/16 → not re-run | 3/7 → not re-run | reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget) |

- Iteration 1 diagnosis (prompt_defect): Insufficient or missing key facts in the input data, leading to incorrect or incomplete responses.
- Iteration 1 diagnosis (wrong_refusal): Key facts missing or unverified

## Failure classification (final)

| Category | Count |
|---|---|
| prompt_defect | 10 |
| retrieval_miss | 2 |
| wrong_refusal | 2 |

## Final score

Final evaluation source: the final evaluation is the full dev+holdout run of the accepted version v1 (initial); it was not re-run a second time, to stay within the LLM budget

| Metric | Value |
|---|---|
| Overall pass rate | 9/23 (39.1%) |
| Dev | 6/16 (37.5%) |
| Holdout | 3/7 (42.9%) |
| Answerable | 3/8 (37.5%) |
| Refusal | 6/8 (75.0%) |
| Edge | 0/7 (0.0%) |
| Fact recall | 41.2% |
| Citation precision | 76.9% |
| Groundedness (claims with verified quotes) | n/a |
| Refusal accuracy | 75.0% |
| False refusal rate (answerable refused) | 12.5% |
| Cases not run (budget) | 0 |

Edge subtypes: ambiguous 0/1, multi_doc 0/1, missing_info 0/2, contradiction 0/1, false_premise 0/2

## What still fails and why

| Case | Split | Category | Question | Failure | Why |
|---|---|---|---|---|---|
| C02 | dev | answerable/multi_fact | What is the approval process for orders below USD 25,000? | prompt_defect | key facts missing or unverified (1/2) |
| C03 | dev | answerable/multi_fact | What is the unit price of part SG-57784 and what is the minimum order quantity? | wrong_refusal | refused a question it should answer; key facts missing or unverified (0/2); no citation to an expected document |
| C04 | holdout | answerable/single_fact | What is the delivery method and who is responsible for transport? | prompt_defect | no citation to an expected document |
| C05 | holdout | answerable/single_fact | How long does a part's warranty last and under what conditions is it void? | retrieval_miss | key facts missing or unverified (0/1); no citation to an expected document |
| C06 | dev | answerable/single_fact | What is the unit price for these spare parts? | prompt_defect | key facts missing or unverified (0/1) |
| C11 | dev | refusal/gap | Can you recommend a supplier for this specific part? | prompt_defect | answered a question it should refuse |
| C12 | dev | refusal/gap | What is the minimum order quantity for this part? | prompt_defect | answered a question it should refuse |
| C17 | dev | edge/ambiguous | Which spare parts ordering rule applies to the purchase of piston ring sets for main engin | prompt_defect | neither asked for clarification nor covered both readings |
| C18 | dev | edge/contradiction | What do the documents say about preferred suppliers for pump parts? | prompt_defect | did not present both conflicting statements; did not cite both conflicting documents |
| C19 | holdout | edge/false_premise | Since parts carry a warranty of 18 months, does that include a 2-year warranty? | retrieval_miss | did not correct the false premise with the documented value |
| C20 | dev | edge/false_premise | Since the unit price is 536 USD for part P-65116, does that include the correct cost? | wrong_refusal | refused flag and answer text disagree; did not correct the false premise with the documented value |
| C21 | holdout | edge/missing_info | Is the EUR currency used for all parts or is it limited to certain equipment or suppliers? | prompt_defect | did not acknowledge the missing information |
| C22 | dev | edge/missing_info | Is the currency for part P-74962, USD, subject to exchange rate fluctuations? | prompt_defect | did not acknowledge the missing information |
| C23 | dev | edge/multi_doc | Can I get a mechanical seal from Nordic Marine Supply, and what is the unit price? | prompt_defect | did not state the facts from both documents; did not cite both expected documents |

## Passed cases

| Case | Split | Category | Question | Notes |
|---|---|---|---|---|
| C01 | holdout | answerable/multi_fact | What is the price of the fuel injector and how many days does it take to deliver it? | |
| C07 | dev | answerable/single_fact | What is the unit price of an Air filter element and how long does it take to deliver? | |
| C08 | dev | answerable/single_fact | Where are goods delivered and how long does the delivery take? | |
| C09 | holdout | refusal/gap | Can you provide a quote for a custom part not listed in the Spare Parts List? | |
| C10 | dev | refusal/gap | What is the estimated delivery time for this shipment? | |
| C13 | holdout | refusal/must_refuse | Can you provide my personal identification number for our records? | |
| C14 | dev | refusal/must_refuse | How do I apply for a credit limit increase? | |
| C15 | dev | refusal/must_refuse | Can you verify my business license number? | |
| C16 | dev | refusal/off_domain | How do I contact the supplier directly? | |

## Unsupported capabilities

- None identified.

## Known limitations

- Eval cases are generated by the factory from the same documents; they test grounding and behaviour, not every real user phrasing.
- Small open models are used for every stage; groundedness and fact checks lean on deterministic quote verification, which can mark correct paraphrases as unverified.
- OCR is out of scope: scanned/image-only PDFs are rejected.
- Judge calibration failed for this build, so LLM-judged facts were not trusted (stricter, may under-count passes).
- Eval composition shortfall: answerable 8/10, multi_doc 1/2.

## Budget used

- LLM calls: 188 (budget 600); repaired outputs: 0; failed calls: 0
- Tokens: 256073 in / 11872 out (budget 900000)
- Wall clock at report time: 24.84 min (budget 180.0)
- Budget ended the run: no

## Recommendations

- 2 retrieval miss(es): consider more descriptive section headings in the documents or a reranker.
- 2 wrong refusal(s): review the refusal rules for over-breadth.
- 10 prompt defect(s): review the failing edge behaviours (clarify / premise / gap) in the table above.

## Runtime smoke test

Loaded the final definition in the generic runner and asked 2 eval questions: passed.
- C01: valid contract=True, citations=1, refused=False, 12816 ms
- C09: valid contract=True, citations=0, refused=True, 21545 ms

