# Agentic Content Compliance System

An agentic pipeline for automated MLR (Medical, Legal, Regulatory) review of
pharmaceutical promotional assets, built on the [Strands Agents](https://github.com/strands-agents)
framework with Amazon Bedrock (Claude) models.

The system extracts content from an asset (PDF/PPTX/DOCX), decomposes it into
discrete content blocks, validates each block against reference documents and
review checks via specialized sub-agents, runs cross-dependency and assembly
gates, and produces a structured review result plus an annotated PDF.

## Documentation

- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — a complete description of how the
  system works: the design principles, the orchestrator, every pipeline stage, the
  reliability hooks, and the configuration model.
- **[docs/EXAMPLE_RUN.md](docs/EXAMPLE_RUN.md)** — a fully **anonymized** end-to-end run
  showing the pipeline in action and the compliance issues it caught.

## How it works (in brief)

A lightweight **orchestrator** agent coordinates a pipeline of short-lived
**sub-agents**, passing data between them as JSON files on disk (never as bulk text in
context) and checkpointing after each stage:

1. **Extraction** — parallel per-page sub-agents pull structured content from the asset
   (vision is used for complex pages).
2. **Decomposition** — a single agent identifies every reviewable content block and
   builds a dependency graph (footnotes ↔ body, data ↔ summary, shared references).
3. **Pre-approval** — already-approved content is deprioritized (skipped in pure Python
   when there are no approved assets).
4. **Validation** — dependency-aware batches run **in parallel**; each sub-agent checks
   every claim against its cited references, requires exact numeric matches, and emits a
   `Pass` / `Fail` / `Manual Review` verdict with source evidence.
5. **Cross-dependency gate** — catches issues that span batches.
6. **Assembly** — a pure-Python step merges results and computes the final metrics.

Finally, `annotate_results.py` stamps the verdicts onto the asset PDF as comments.
Reliability hooks add intelligent (LLM-classified) retries, observability logging, and
self-healing. Full detail is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Repository contents

This repository contains **source code only**. No data, assets, references,
review outputs, knowledge bases, environment files, or other confidential
material are included or tracked (see `.gitignore`).

### What is *not* in this repository (and why)

The original development environment also contained the items below. They were
**deliberately excluded** when publishing because they are confidential, proprietary,
or environment-specific. They are **not present here**:

| Excluded | What it was | Why |
|----------|-------------|-----|
| `.env` | Real AWS credentials for Bedrock | Secrets — use `.env.example` (names only, no values) |
| `data/` (~43 MB) | Runtime tree: assets, references, approved, results, sessions, indexes, logs | Real client material + outputs; created locally on first run |
| `Real world data/` (~32 MB) | Actual pharmaceutical assets and reference sets | Confidential client material |
| `Runs/` | Internal end-to-end run analyses tied to real assets | Real product/study/clinical data — a scrubbed example is published as [docs/EXAMPLE_RUN.md](docs/EXAMPLE_RUN.md) |
| Internal docs | `IMPLEMENTATION_PLAN.md`, `LEARNINGS.md`, `STATUS.md`, `STRANDS_COMPREHENSIVE_GUIDE.md` | Internal planning/notes, not part of the product |
| `__pycache__/`, `*.pyc` | Python build artifacts | Regenerated automatically |
| Hardcoded test credentials | AWS keys once embedded in `test_*.py` | Removed; tests now load from `.env` |

```
mlr_review_system/
├── main.py                 # CLI entry point
├── config.py               # Central configuration (model IDs, paths, thresholds)
├── annotate_results.py     # Standalone PDF annotation script
├── requirements.txt        # Python dependencies
├── agents/                 # Orchestrator, sub-agents, hooks, logging
├── models/                 # Pydantic data models
├── tools/                  # Extraction, search, annotation, assembly tools
├── prompts/                # System prompts for orchestrator and validators
├── skills/                 # Skill definitions for validation specialties
└── test_*.py               # Connectivity and unit tests
```

## Setup

1. Create and activate a virtual environment:

   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # macOS/Linux
   source .venv/bin/activate
   ```

2. Install dependencies:

   ```bash
   pip install -r mlr_review_system/requirements.txt
   ```

3. Configure credentials. Copy the example env file and fill in your own
   AWS credentials with Bedrock access:

   ```bash
   cp .env.example .env
   ```

   > The `.env` file is git-ignored. **Never commit credentials.**

## Usage

Run from inside the package directory (it resolves `./data` relative to the cwd):

```bash
cd mlr_review_system
python main.py --asset "./data/assets/your_asset.pdf" \
               --requirements "Check against the applicable code of practice"
```

The `data/` directory is created on first run and holds inputs and outputs
locally; it is never committed.

## Security

- Credentials are loaded from a local `.env` file only — never hardcoded.
- Confidential assets, references, and review outputs stay local and are
  excluded by `.gitignore`.
- If you believe any credential has been exposed, rotate it immediately.
