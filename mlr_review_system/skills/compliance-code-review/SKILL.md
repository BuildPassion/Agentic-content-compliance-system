---
name: compliance-code-review
description: Review asset content against compliance code documents (ABPI, FDA, EMA guidelines)
allowed-tools: search_reference read_reference_page file_read
---

# Compliance Code Review Protocol

## When to Use This Skill
Activate when review check documents (e.g., ABPI Code of Practice, FDA guidelines)
have been provided by the user for checking the asset against.

## Review Process:
1. Identify which clauses from the compliance document apply to each content component
2. Check if the content component adheres to or breaches any applicable clause
3. For EACH potential breach:
   a. Identify the specific clause number
   b. Check against the SMPC or other authoritative references
   c. If the SMPC supports the claim → the breach may be mitigated
   d. If the SMPC does not support → confirmed breach
4. Always provide the clause number in the explanation

## Cross-Reference with SMPC:
- A claim might technically breach a compliance code clause
- BUT if the SMPC (Summary of Product Characteristics) provides supporting evidence,
  this context is critical
- Always check both the compliance code AND the SMPC before concluding breach/no-breach

## Output Requirements:
- Cite the specific clause number being breached
- Explain why it constitutes a breach
- Note if SMPC evidence mitigates the breach
- Provide the content suggestion to correct the breach

## Content Appropriateness:
- Check if content is appropriate for the context and purpose of the asset
- Consider the target audience (HCPs, patients, general public)
- Ensure the content is balanced (not misleading by omission)
