---
name: mlr-numerical-validation
description: Rules for validating numerical values, statistics, and quantitative claims with exact precision
allowed-tools: search_reference read_reference_page
---

# MLR Numerical Validation Protocol

## When to Use This Skill
Activate when a content block contains numerical values, percentages, statistical measures,
or quantitative claims of any kind.

## Core Rule: EXACT MATCH ONLY
- Numerical data MUST be an EXACT match to the source data
- Rounding is NOT acceptable. If source says 14.2%, asset must say 14.2%, not 14%
- Truncation is NOT acceptable. If source says 77.3%, asset cannot say 77%
- Unit conversion must be precise

## What Constitutes Numerical Content:
- Percentages (response rates, survival rates, p-values)
- Counts (patient numbers, sample sizes)
- Measures (median OS, PFS, duration)
- Statistical values (HR, CI, odds ratio, relative risk)
- Dosages (mg, mg/kg, mL)
- Time periods (months, weeks, days)
- Ranges (95% CI: 0.65-0.89)

## Validation Steps:
1. Identify every number in the content block
2. For each number, find the EXACT corresponding value in the reference
3. Compare character-by-character: 14.2 ≠ 14.20 is acceptable (trailing zeros ok),
   but 14.2 ≠ 14 is NOT acceptable
4. Check units match (months vs weeks, mg vs g)
5. Check the context matches (the number refers to the same measure in both places)

## Special Cases:
- **Ranges**: Both endpoints must match exactly (e.g., 95% CI: 0.65-0.89)
- **p-values**: Must match exactly (p<0.001 is not the same as p=0.0003)
- **Sample sizes**: Must match exactly (n=245 ≠ n=244)
- **Denominators**: In fractions, both numerator and denominator must match

## Inequality Symbols:
- ≤ is NOT the same as <
- ≥ is NOT the same as >
- These are often misread by OCR — verify carefully
