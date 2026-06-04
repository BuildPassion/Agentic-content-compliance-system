---
name: mlr-visual-validation
description: Protocol for validating tables, infographics, KM plots, and graphs with element-level detail
allowed-tools: search_reference read_reference_page exhaustive_reference_scan
---

# MLR Visual Content Validation Protocol

## When to Use This Skill
Activate when validating content blocks of type "table", "image", "infographic", "graph", or "km_plot".

## Step V1: Content Map Construction (MANDATORY BEFORE ANY VALIDATION)

Before validating, build an EXPLICIT sub-element list. Do NOT proceed until ALL sub-elements are listed.

### Sub-elements to identify:
- **Titles and captions** of the table/figure
- **All headers** — including content within headers, units (mg, %, months, etc.)
- **Legends** — color codes, line styles, markers
- **Labels and annotations** — axis labels, data point labels
- **Sample sizes** (n=X) for each group/arm
- **All data cells** — every numeric value, range, percentage
- **Totals and denominators**
- **Footnotes** — every symbol (*, †, ‡, a, b) and its meaning
- **Superscripts** on any element
- **"Adapted from..." notes** — source attributions
- **Embedded elements** — tables within figures, inset graphs

### For Tables Specifically:
- Every column header and its units
- Every row header
- Every individual cell value (exact — no rounding)
- All p-values, confidence intervals, hazard ratios
- All footnotes and their definitions
- Any symbols and their meanings in the table footer

### For KM Plots Specifically:
- Survival rates at key timepoints
- Number at risk at each timepoint
- Median survival values
- Hazard ratios and confidence intervals
- p-values
- Legend entries and line styles
- Censoring marks

### For Bar Charts / Graphs:
- Axis labels and scales
- Data values (exact)
- Error bars and their meaning
- Legend entries
- Statistical annotations

## Step V2: Element-by-Element Validation (MANDATORY FOR EVERY SUB-ELEMENT)

Validate EVERY sub-element in the content map against cited references:

1. No summarization of "major claims" — EACH sub-element gets its own check
2. If ANY sub-element is unsubstantiated or contradicted → that sub-element FAILS
3. Even if one sub-element fails, CHECK ALL REMAINING sub-elements
4. The overall component FAILS if ANY sub-element fails

## Common-Sense Skip Rule
ONLY decorative shapes and backgrounds may be skipped.
ALL text, numeric claims, legends, footnotes, headers, symbols, disclaimers, and tables MUST be validated.

## Completeness Gate
Do NOT finalize results until the content map shows 100% of sub-elements accounted for with Pass/Fail.

## Textual-Visual Association Check
Check if visual elements are consistent with associated text:
- Example: If text says "Potassium" but the accompanying symbol shows Calcium → FAIL
- Check that colors in legends match their descriptions
- Check that axis labels match the data being presented

## Output Format
Report as ONE content component with element-level validation breakdown.
Include for each sub-element:
- The sub-element content
- Pass/Fail
- One-line rationale with source reference
