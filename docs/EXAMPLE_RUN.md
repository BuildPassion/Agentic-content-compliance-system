# Example End-to-End Run (Anonymized)

> **This is an anonymized illustration.** Every product name, study name, reference,
> clinical figure, file path, and identifier below has been **replaced with fictional
> placeholders** for confidentiality. No real asset or patient data appears
> here. The *structure*, *timings*, *stage behavior*, and *types of findings* reflect
> a genuine end-to-end run; the *content* is invented.

This walk-through shows one full review of a 6-page promotional slide deck for a
fictional product, **"Product X"**, in a pediatric indication. It illustrates how the
pipeline behaves end to end — including how it recovers from transient failures and,
most importantly, the kinds of compliance issues it catches.

---

## 1. Executive summary

| Metric | Value |
|--------|-------|
| **Total end-to-end time** | **50 min 27s** |
| Effective time (minus retry waste) | ~41 min |
| Time lost to transient failures | ~9.5 min |
| Extraction attempts | 3 (2 transient failures + 1 success) |
| **Total content blocks** | **31** |
| **Pass** | 19 (61.3%) |
| **Fail** | 2 (6.5%) |
| **Manual Review** | 10 (32.3%) |
| Validation batches | 5 (parallel) |
| Cross-dependency issues found | 2 |
| Error classifications by the fast model | 3 (2 retryable, 1 non-retryable) |

**Outcome:** the asset was *not* cleared — two claims failed and ten require human
follow-up. The two failures are exactly the kind of subtle compliance issues this
review process exists to catch (details in [§5](#5-what-the-system-caught)).

---

## 2. The asset and reference library (anonymized)

- **Asset:** `sample_asset.pdf` — 6-page evidence-sharing slide deck, ~275 KB.
- **Reference library:** 8 source documents the claims must be checked against:

| Key | Document (anonymized) | Role |
|-----|------------------------|------|
| `ref_1` | Reference 1 — conference poster | Pivotal pediatric study (`STUDY-PED-1`) data |
| `ref_2_label` | Reference 2 — product label / regulatory assessment report | Dosing, indication, pooled safety |
| `ref_3` | Reference 3 — journal article | Pediatric efficacy |
| `ref_4_obs` | Reference 4 — observational study | Response-score **measurement properties only — no trial efficacy data** |
| `ref_5` | Reference 5 — journal article | Adult efficacy/safety |
| `ref_6` | Reference 6 — journal article (with supplement) | Comparative data |
| `ref_7` | Reference 7 — journal article | Long-term safety |
| `ref_8` | Reference 8 — journal article | Background |

---

## 3. Pipeline timeline — stage by stage

### Stage 1 — Extraction (14 min 7s, 3 attempts)

The costliest stage, mostly due to two transient failures.

- **Attempt 1 — failed (network read timeout):** the extraction sub-agent correctly
  scanned the text, flagged pages 2–6 as complex (charts/tables/mixed layouts), ran
  vision extraction on them, and began writing the structured result. While streaming
  a large output, the model API connection hit its read timeout.
  - The **`ToolRetryHook`** sent the error to the fast classifier model, which labeled
    it **retryable** ("transient network issue"). The stage retried after a short
    backoff.
- **Attempt 2 — failed (premature stream termination):** again classified
  **retryable**; retried.
- **Attempt 3 — success:** extraction completed and wrote `extraction_result.json`.

> **Why this happened and how it's mitigated:** emitting an entire document's structure
> in one model response can exceed the API stream timeout. The current design splits
> extraction **per page in parallel**, which keeps each response small; the historical
> single-shot behavior is what produced these retries.

### Stage 2 — Decomposition (5 min 23s, 1 attempt)

Clean first-pass success. The agent read the extraction output and produced **31
content blocks** across 6 pages — 22 text, 2 graph, 3 infographic, plus footnote/
reference/abbreviation blocks — and resolved all **8 references** to their library
entries. It also built the dependency graph (which footnotes gate which body claims,
which summaries depend on which data blocks).

### Stage 3 — Pre-approval (7 seconds)

**Short-circuited.** No previously approved assets were present, so the stage skipped
the model entirely in Python and passed all blocks through for full validation.

### Stage 4 — Batching & reference map (3 min 35s)

The orchestrator grouped the 31 dependency-aware blocks into **5 batches** and wrote a
`reference_map.json` linking each citation key to its source document.

### Stage 5 — Validation (15 min 59s, 5 parallel batches)

Each batch ran in its own sub-agent with the relevant validation skills pre-loaded.

| Batch | Blocks | Pass | Fail | Manual Review |
|-------|--------|------|------|---------------|
| Batch 1 | 6 | 6 | 0 | 0 |
| Batch 2 | 6 | 1 | 1 | 4 |
| Batch 3 | 6 | 5 | 1 | 0 |
| Batch 4 | 5 | 3 | 0 | 2 |
| Batch 5 | 8 | 5 | 0 | 3 |
| **Total** | **31** | **19** | **2** | **10** |

**Depth of checking (example — a body-text block):** one block alone had **8 distinct
claims** individually verified against the source, including an arithmetic cross-check
of a stated total:

```json
{
  "block_id": "page2_block2",
  "claims_verified": [
    {"claim": "Phase 3 study",                          "match": "Exact", "result": "Pass"},
    {"claim": "pediatric patients (aged 2 to <18 years)","match": "Exact", "result": "Pass"},
    {"claim": "moderate-to-severe disease",             "match": "Exact", "result": "Pass"},
    {"claim": "N=400",  "match": "Exact — 100+100+100+100=400", "result": "Pass"},
    {"claim": "out to 52 weeks",                         "match": "Exact", "result": "Pass"},
    {"claim": "Responders: CRS score of 0 or 1",         "match": "Exact", "result": "Pass"},
    {"claim": "Partial responders: CRS score of 2",      "match": "Exact", "result": "Pass"},
    {"claim": "Non-responders: rescue or CRS 3 or 4",    "match": "Exact", "result": "Pass"}
  ]
}
```

### Stage 6 — Cross-dependency quality gate (5 min 8s)

Found **2 inter-batch issues** (see [§5](#5-what-the-system-caught)). It determined no
re-validation was required — the issues were documented for the human reviewer rather
than changing individual verdicts.

### Stage 7 — Assembly (5 min 31s)

Merged all 5 batch result files, computed the quality metrics, and wrote the final
`results.json` (31 blocks: 19 Pass / 2 Fail / 10 Manual Review, 100% coverage).

### Post-assembly — self-healing hook (false positive)

The `SelfHealingHook` fired because it saw "Manual Review" in the output and treated it
as an unresolved error. "Manual Review" is actually a *valid verdict*, so this was a
benign false positive that added ~30s — a known tuning item (the trigger list should
not include valid verdict names).

---

## 4. Reliability behavior observed

- **Smart retry:** the fast classifier model made **3/3 correct** retry decisions —
  retrying two transient stream failures and **not** retrying a permission error
  (which would never succeed on retry), saving wasted cycles.
- **Self-recovery:** when the assembly step accidentally tried to read a *directory* as
  if it were a file, the agent recognized the error, enumerated the individual batch
  result files, and read them one by one.
- **Full observability:** every tool and model call was logged, allowing this entire
  timeline to be reconstructed after the fact.

---

## 5. What the system caught

This is the point of the whole pipeline. Two **failures** and two **cross-block
issues** were surfaced that are easy for a human to miss.

### FAIL 1 — Inappropriate citation on an efficacy heading

> An efficacy slide heading cited **Reference 4**, but Reference 4 is an *observational
> study about how the response score is measured* — it contains **no efficacy trial
> data** for Product X. Using it to support an efficacy claim is an inappropriate
> citation.

### FAIL 2 — Unsupported safety superlative

> A safety panel was headed **"No serious side effects."** The cited source does **not**
> support this: it reports that a small proportion of patients (~3%) discontinued
> treatment due to adverse events, and that some common adverse events (e.g.
> common-cold-type symptoms ~14%, a seasonal viral infection ~19%) occurred *more*
> frequently than the events the panel listed. The blanket "no serious side effects"
> claim overstates the safety profile.

### Cross-dependency issue 1 — citation cascade

> The same inappropriate **Reference 4** citation appeared on **three** blocks across
> different batches (one Fail, two Manual Review). The quality gate consolidated these
> into a single finding: *remove Reference 4 from all three blocks — it supports only
> score-measurement properties, not efficacy outcomes.*

### Cross-dependency issue 2 — superscript misassignment

> A footnote superscript appeared to point at the wrong reference (a journal article
> rather than the product label that actually backs the dosing language). Flagged for
> the reviewer to correct the citation numbering.

### Representative Manual-Review reasons

- A cited label/version date did not match the label version on file.
- A figure could not be read because of a permissions error on the source PDF.
- Specific chart values needed human visual confirmation.
- A referenced study's sample size could not be confirmed in the cited source.

---

## 6. Full per-block verdicts (anonymized)

| Block | Page | Role | Result | Finding |
|-------|------|------|--------|---------|
| page1_block1 | 1 | title heading | Pass | No citation required (branding) |
| page1_block2 | 1 | abbreviation footer | Pass | Standard abbreviation |
| page1_block3 | 1 | document code footer | Pass | Administrative metadata |
| page2_block1 | 2 | slide heading | Pass | Study name confirmed in Reference 1 |
| page2_block2 | 2 | body text | Pass | All 8 claims verified exactly |
| page2_block3 | 2 | study-design diagram | Pass | All diagram elements confirmed |
| page2_block4 | 2 | abbreviations | Pass | Standard abbreviations |
| page2_block5 | 2 | reference list | Manual Review | Label/version date discrepancy |
| page2_block6 | 2 | footnote block | Manual Review | Source figure not visually extractable |
| page3_block1 | 3 | slide heading | Pass | Sustained-efficacy claim confirmed |
| page3_block2 | 3 | efficacy line graph | Manual Review | Reference 4 inappropriate + needs visual confirmation |
| page3_block3 | 3 | abbreviations | Pass | Terms correctly defined |
| page3_block4 | 3 | footnote block | Manual Review | Possible superscript misassignment |
| page3_block5 | 3 | reference list | Manual Review | Reference 4 appropriateness + date |
| page4_block1 | 4 | slide heading | **FAIL** | Reference 4 cited on efficacy heading — inappropriate |
| page4_block2 | 4 | efficacy line graph | Manual Review | Same Reference 4 issue + visual confirmation |
| page4_block3 | 4 | footnote block | Pass | Formula and dosing confirmed |
| page4_block4 | 4 | abbreviations | Pass | Standard abbreviation |
| page4_block5 | 4 | reference list | Manual Review | Reference 4 + date resolution |
| page5_block1 | 5 | slide heading | Pass | Safety-consistency claim confirmed |
| page5_block2 | 5 | body text | Pass | Pooled population size confirmed |
| page5_block3 | 5 | safety highlight boxes | **FAIL** | "No serious side effects" not supported by source |
| page5_block4 | 5 | aggregate safety statement | Pass | Pooled patient/patient-year totals confirmed |
| page5_block5 | 5 | footnote block | Pass | All numerical values confirmed |
| page5_block6 | 5 | abbreviations | Pass | Correct |
| page5_block7 | 5 | reference list | Pass | All references verified |
| page6_block1 | 6 | slide heading | Pass | Consistent with evidence shown |
| page6_block2 | 6 | benefit-risk visual | Manual Review | Reference scope mismatch (adult vs pediatric) |
| page6_block3 | 6 | footnote block | Manual Review | Study sample size not confirmed in cited source |
| page6_block4 | 6 | abbreviations | Pass | Standard abbreviation |
| page6_block5 | 6 | reference list | Pass | All references verified |

---

## 7. Takeaways

- The pipeline ran the **complete flow** — extraction → decomposition → pre-approval →
  batched validation → cross-dependency gate → assembly — and produced a structured,
  auditable verdict for **every** content block with **100% coverage**.
- It **self-recovered** from three separate transient/operational failures without
  human intervention.
- Most importantly, it **caught real compliance problems**: an inappropriate citation
  on an efficacy claim and an overstated safety headline — each with a specific,
  source-backed explanation a reviewer can act on.

For the architecture behind this run, see **[ARCHITECTURE.md](ARCHITECTURE.md)**.
