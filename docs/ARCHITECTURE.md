# How the System Works

This document explains the architecture of the Agentic Content Compliance System —
an automated **MLR (Medical, Legal, Regulatory) review** pipeline for pharmaceutical
promotional assets, built on the [Strands Agents](https://github.com/strands-agents)
framework with Claude models served via Amazon Bedrock.

> **Confidentiality note:** This repository contains source code only. All examples
> in this document use fictional, anonymized data. See
> [What is *not* in this repository](#what-is-not-in-this-repository) at the end.

---

## 1. The problem it solves

Before a pharmaceutical promotional asset (a slide deck, infographic, brochure, etc.)
can be used, every claim on it must be checked against approved source documents —
clinical trial publications, the product's regulatory label/SmPC, posters, and other
references. A human MLR reviewer must verify that:

- Every claim is supported by a cited reference.
- Every citation is *appropriate* for the claim it backs (e.g. an efficacy claim is
  not supported by a citation that contains no efficacy data).
- Every number matches its source **exactly** (no rounding, no transcription drift).
- Safety statements are not overstated.
- Footnotes, superscripts, and abbreviations are correctly assigned.

This is slow, detailed, and error-prone. The system automates the first full pass:
it decomposes an asset into individual claims, validates each against the reference
library, and produces a structured verdict (**Pass / Fail / Manual Review**) per
content block, plus an annotated PDF.

---

## 2. Design principles

The whole system is organized around four rules that keep a long, multi-stage review
reliable and within model context limits:

1. **Delegate, never accumulate.** A lightweight *orchestrator* coordinates the
   review but never reads bulk content into its own context. All heavy lifting is
   done by short-lived *sub-agents*, each with a fresh context.
2. **All data flows through files.** Every stage reads and writes JSON files on disk
   and passes *file paths* (never raw content) to the next stage. This keeps the
   orchestrator's context tiny and makes every step inspectable and resumable.
3. **Checkpoint after every stage.** Progress is saved after each stage so an
   interrupted review can resume from the last successful point.
4. **Never silently drop content.** If a block cannot be validated, it is marked
   **Manual Review** — never skipped.

---

## 3. High-level architecture

```
                         ┌──────────────────────────────┐
   main.py  ───────────► │        ORCHESTRATOR           │  (lightweight, coordinates only)
   (CLI entry point)     │  Strands Agent + Bedrock      │
                         │  sliding-window memory,        │
                         │  file-based session + hooks    │
                         └───────────────┬────────────────┘
                                         │ delegates each stage to a fresh sub-agent
        ┌───────────────┬───────────────┼───────────────┬───────────────┬──────────────┐
        ▼               ▼               ▼               ▼               ▼              ▼
   1. Extraction   2. Decomposition  3. Pre-approval  4. Validation  5. Cross-dep   6. Assembly
   (parallel        (single agent,    (short-circuit   (N parallel    quality gate   (pure Python,
    per-page         dependency-aware  if no approved   batch agents   (inter-batch   no LLM)
    sub-agents)      block mapping)    assets)          + skills)      issues only)
        │                                                                              │
        └──────────────────── every stage reads/writes JSON in ./data/sessions/{job}/ ┘
                                         │
                                         ▼
                          ./data/results/{job_id}_results.json
                                         │
                                         ▼
                  annotate_results.py → annotated PDF with per-block comments
```

Each stage is described below.

---

## 4. The orchestrator

`main.py` builds the orchestrator via `agents/orchestrator.py`. It is a Strands
`Agent` configured with:

- A **Bedrock model** (Claude Sonnet by default; configurable per role in `config.py`),
  with **extended thinking** enabled and generous read timeouts for large outputs.
- A **`SlidingWindowConversationManager`** (window of 40 turns) so the orchestrator's
  context stays bounded over a long review.
- A **`FileSessionManager`** that persists the session under `./data/sessions/`.
- A system prompt (`prompts/orchestrator_system.md`) describing the strict stage order.
- A set of **tools**: the six `run_*_agent` sub-agent launchers plus direct tools
  (reference search, vision extraction, progress save/load, file read/write, batch
  creation).
- Four **hooks** (see [§6](#6-reliability-hooks)).

The orchestrator's job is purely to sequence stages, pass file paths between them,
checkpoint progress, and decide what to do on failure.

---

## 5. The pipeline stages

### Stage 1 — Extraction (`run_extraction_agent`)

Converts the raw asset into structured, per-page content.

1. A **scout** sub-agent does a fast text pass to determine the page count and which
   pages are "complex" (tables, figures, mixed or overlapping layouts).
2. One **extraction sub-agent per page** is then spawned **in parallel** (thread pool,
   up to 6 at a time). Complex pages are extracted with **vision** (the page is
   rendered to an image and read by the model); simple pages use text extraction.
3. The per-page results are merged into `extraction_result.json`.

Running per page in parallel keeps each model response small, which avoids the stream
timeouts that occur when a model tries to emit an entire document's structure in one
response.

### Stage 2 — Decomposition (`run_decomposition_agent`)

Turns extracted content into a list of individually reviewable **content blocks**.

This stage is deliberately **not** parallelized, because it needs whole-document
visibility: superscripts in body text map to footnotes defined elsewhere, blocks
cross-reference each other ("see Table 2"), and citation numbering must be globally
consistent. For each block it records the type (text, table, graph, infographic,
footnote, etc.), the exact verbatim content, cited references, whether it contains
numerical data, and — critically — its **dependencies**.

A mandatory second pass builds a dependency graph across all blocks and assigns:

- `depends_on` / `depended_on_by` — e.g. a body claim depends on the footnote that
  defines its qualifier, or on the data table it summarizes.
- `validation_group` — blocks that must be validated together (shared reference,
  footnote + body, data + summary).
- `validation_order` — within a group, foundations (footnotes, definitions, data) are
  validated *before* the claims that build on them.

For large assets the agent writes blocks incrementally in part files (then merged) to
stay under model output limits.

### Stage 3 — Pre-approval (`run_preapproval_agent`)

Checks each block against a library of previously approved assets so already-cleared
content can be deprioritized. If the approved-assets directory is empty, the stage
**short-circuits in pure Python** (no model call) — a meaningful time saving.

### Stage 4 — Validation (the core)

This is where claims are actually checked.

1. **`create_validation_batches`** (a deterministic, non-LLM tool) reads the
   dependency metadata and groups co-dependent blocks into batches, ordered so
   dependencies are validated first.
2. The orchestrator launches **`run_validation_agent` for every batch concurrently**
   in a single turn — batches are independent and run in parallel.
3. Each validation sub-agent has the relevant **skills pre-loaded into its prompt**
   (text / numerical / visual validation protocols, selected based on the block types
   in the batch — see `skills/`). It then, for each block:
   - applies the right protocol,
   - searches every cited reference (`search_reference`), reads candidate pages
     (`read_reference_page`), and falls back to an `exhaustive_reference_scan` if a
     claim is not found,
   - visually verifies data points in charts/tables via vision when needed,
   - requires **exact** numerical matches (no rounding),
   - writes a structured result (`Pass` / `Fail` / `Manual Review`) with the source
     evidence and citations it relied on.
4. Each batch then runs an **intra-batch consistency check**: dependency-chain
   verification (if a footnote failed, re-examine the body that uses it),
   shared-reference consistency, and data-vs-characterization checks.

### Stage 5 — Cross-dependency quality gate (`run_cross_dependency_agent`)

Because validation is batched, some issues span batches. This stage looks **only** at
inter-batch problems:

- the same reference assessed differently by two batches,
- a block failing in one batch while a related block passes in another,
- the full ripple effect of a reference that is missing from the library.

If it finds nothing, the review proceeds; otherwise flagged blocks can be re-validated.

### Stage 6 — Assembly (`run_assembly_agent`)

Fully **programmatic** — no model call. It merges every batch's results, computes the
quality metrics (total blocks, passed / failed / manual review, coverage, pass rate),
derives an overall recommendation, and writes the final
`./data/results/{job_id}_results.json`.

### Post-pipeline — Annotation (`annotate_results.py`)

A standalone script reads the final results plus the block locations and produces an
**annotated PDF**, placing each verdict as a comment on the asset so a human reviewer
sees findings in context.

---

## 6. Reliability hooks

Strands lifecycle hooks make long runs robust (`agents/hooks.py`):

- **`ToolRetryHook`** — when a tool errors, the error is sent to a fast **Claude Haiku**
  model that classifies it as *retryable* (e.g. a transient network/stream timeout) or
  *non-retryable* (e.g. a permission error). Only retryable errors are retried, with
  backoff. Classifications are cached to avoid repeat calls for identical errors.
- **`ModelRetryHook`** — retries transient model-level errors (throttling, service
  unavailable).
- **`ObservabilityHook`** — logs every tool/model call, enabling full timeline
  reconstruction from the log file.
- **`SelfHealingHook`** — after a run, inspects the output for unresolved-issue
  signals and can trigger a follow-up pass.

---

## 7. Models and configuration

All tunables live in `config.py` and can be overridden by environment variables:

- **Per-role model assignment** — orchestrator, extraction, decomposition, validation,
  cross-dependency, and assembly can each use a different model. Defaults to Claude
  Sonnet; Claude Opus is available for higher-stakes roles; Claude Haiku powers the
  cheap error-classification path.
- **Directory layout** (`./data/...`), DPI for page rendering, search/fuzzy-match
  thresholds, batch sizes, concurrency limits, retry counts, and Bedrock timeouts.

Credentials are read from a local `.env` file (see `.env.example`) — never hardcoded.

---

## 8. Code map

```
mlr_review_system/
├── main.py                 # CLI entry point; runs the full pipeline, then annotation
├── config.py               # Central configuration (models, paths, thresholds)
├── annotate_results.py     # Standalone PDF annotation
├── agents/
│   ├── orchestrator.py     # Builds the coordinating agent
│   ├── sub_agents.py       # The six run_*_agent stage factories
│   ├── hooks.py            # Retry / observability / self-healing hooks
│   └── logging_handlers.py # Callback handlers for structured logging
├── models/                 # Pydantic schemas (asset, content, job, reference, validation)
├── tools/                  # Extraction, reference search, annotation, assembly, progress
├── prompts/                # Orchestrator + validation system prompts
└── skills/                 # Text / numerical / visual validation protocols
```

See **[EXAMPLE_RUN.md](EXAMPLE_RUN.md)** for a full, anonymized walk-through of one
end-to-end review, including the issues the system caught.

---

## What is *not* in this repository

This repo is intentionally **code-only**. The following existed in the original
development environment and were deliberately **excluded** when publishing, because
they contain confidential, proprietary, or environment-specific material. They are not
here:

| Excluded item | What it was | Why excluded |
|---------------|-------------|--------------|
| `.env` | Real AWS credentials for Bedrock | Secrets. A safe `.env.example` (names only, blank values) is provided instead. |
| `data/` (≈43 MB) | Runtime working tree: `assets/`, `references/`, `approved/`, `results/`, `sessions/`, `indexes/`, `logs/`, `temp/` | Real client assets, reference PDFs, review outputs, logs, and search indexes. Created locally on first run. |
| `Real world data/` (≈32 MB) | Actual pharmaceutical promotional assets and their reference document sets | Confidential client material. |
| `Runs/` | Six internal end-to-end run analyses tied to real assets | Contain real product names, study citations, and clinical figures. The published [EXAMPLE_RUN.md](EXAMPLE_RUN.md) is a fully **anonymized** rewrite of one of these. |
| Internal design docs | `IMPLEMENTATION_PLAN.md`, `LEARNINGS.md`, `STATUS.md`, `STRANDS_COMPREHENSIVE_GUIDE.md` | Internal planning/notes, not part of the shipped product. |
| `__pycache__/`, `*.pyc` | Python build artifacts | Regenerated automatically. |
| Hardcoded test credentials | AWS keys previously embedded in `test_*.py` | Removed; tests now load credentials from `.env`. |

In short: **all source code is here; no data, no secrets, no confidential client
material, and no internal-only documentation.**
