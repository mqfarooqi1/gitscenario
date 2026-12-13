# Contributing

The repository is private while the first release is prepared; it will open to outside
contributions after that. These notes apply from then on.

## Setup

```
git clone https://github.com/mqfarooqi1/gitscenario
cd gitscenario
python -m venv .venv
# Windows: .venv\Scripts\activate   macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

Python 3.12 or newer and `git` on PATH.

## Checks (all must pass)

```
ruff format --check src tests benchmarks
ruff check src tests benchmarks
mypy
pytest
```

Network test (clones from GitHub): set `GITSCENARIO_NETWORK_TESTS=1`.

## Rules

- **Never execute repository code** in the scan path. Parse only.
- Every new claim the tool makes needs a source span and an evidence class. If something
  cannot be resolved, add an `Uncertainty`, not a guess.
- Behaviour changes need tests. Extractor changes need inline-source tests with exact
  expected values, and new rows in `benchmarks/labels.json` where it applies.
- Performance claims need a measurement in `docs/research/BENCHMARKS.md` from
  `benchmarks/run.py`.
- BIR changes: bump `BIR_VERSION`, add a migration for minor bumps, regenerate the schema
  (`gitscenario schema -o schemas/bir-<version>.schema.json`), update `docs/specifications/BIR.md`.
- New adapters: see `docs/architecture/ADAPTERS.md`.

## Commits and pull requests

Small, focused commits with a clear message. Describe what changed and how it was verified.
By contributing you agree your contribution is licensed under Apache-2.0.

Security issues: see [SECURITY.md](SECURITY.md), not public issues.
