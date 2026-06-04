---
name: mlr-text-validation
description: Rules and protocol for validating text content components in pharma assets against cited references
allowed-tools: search_reference read_reference_page exhaustive_reference_scan
---

# MLR Text Content Validation Protocol

## When to Use This Skill
Activate when validating content blocks of type "text" — paragraphs, claims, statements, bullet points.

## Content Fidelity Rules
- You MUST capture the content component EXACTLY as presented — every word, number, symbol, superscript
- Any deviation, however minor, from the as-is content is unacceptable
- Reproduce the content exactly as it appears in the asset

## Superscript Processing Rules
1. Perform character-level inspection of EVERY superscript block
2. Read each character individually in exact order
3. NEVER skip, merge, normalize, or combine superscript characters
4. Multiple markers together (e.g., 1,a,$) are THREE separate references:
   - Numeric '1' → cited reference file (for content validation)
   - Alphabetic 'a' → footnote marker (validate footnote WITH the content)
   - Symbol '$' → another footnote marker (validate this footnote too)
5. Process each marker independently — never combine '1,a' into '1a'

## Reference Checking Protocol (MANDATORY — DO NOT SKIP STEPS)

### Step 1: Check ALL cited references
For EVERY reference cited by the content block's superscripts:
- Search the reference using broad search terms (include synonyms, abbreviations)
- Read candidate pages visually for thorough understanding
- Do NOT stop at the first reference that validates — check ALL cited references

### Step 2: Thorough search before concluding "not found"
- If keyword search doesn't find evidence, read the table of contents
- Check sections that COULD contain the information
- Perform exhaustive scan of remaining unchecked pages
- ONLY after exhaustive scan can you conclude "information not found"

### Step 3: Cross-reference with footnotes
- If the content has footnote markers, find and validate each footnote
- The footnote must be accurate and relevant in the context of the content

## Pass/Fail Criteria
A content component PASSES if:
- All referenced sources independently provide complete evidence, OR
- At least one source provides complete evidence and others provide partial consistent evidence, OR
- Multiple sources each provide partial evidence that collectively substantiate the content

A content component FAILS if:
- The content cannot be jointly substantiated by all referenced sources, OR
- Any referenced source provides contradictory or materially inconsistent information

## Footnote Handling
- If a content component has associated footnotes (indicated by superscript), they MUST be
  reviewed and validated along with the content component
- Check for relevance AND accuracy in direct context of the content component

## Priority Order for Checking
1. Cited references (highest priority — check these FIRST and THOROUGHLY)
2. Only when cited references lack information → check other references
3. Do NOT get biased by file names — the content of the reference is what matters
