# Agentic Content Compliance System

An agentic pipeline for automated MLR (Medical, Legal, Regulatory) review of
pharmaceutical promotional assets, built on the [Strands Agents](https://github.com/strands-agents)
framework with Amazon Bedrock (Claude) models.

The system extracts content from an asset (PDF/PPTX/DOCX), decomposes it into
discrete content blocks, validates each block against reference documents and
review checks via specialized sub-agents, runs cross-dependency and assembly
gates, and produces a structured review result plus an annotated PDF.

## Repository contents

This repository contains **source code only**. No data, assets, references,
review outputs, knowledge bases, environment files, or other confidential
material are included or tracked (see `.gitignore`).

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
