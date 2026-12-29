# Unreal Context Summary

## Project status

**Gold.** This is a public release tool. Preserve the source log, keep diagnostics bounded, and keep log contents and paths out of the usage ledger. Use synthetic data in tests and public examples.

## Before merging

- Reproduce defects with a regression test. Run `python -m unittest discover -s tests` and `python tools/benchmark.py` from the repository root. Investigate changes in diagnosis, line numbers and summary size.
- Require the release preview, six package checks and three standalone builds. Maintain at least 95% combined statement and branch coverage for the CLI and 90% across the release tools. Check the installed command outside the checkout.
- Follow [RELEASING.md](RELEASING.md) for labels and recovery. Keep the Python package free of runtime dependencies and preserve compatibility with Python 3.10 or later. Document any breaking change and use the major release label.

## After merging

Confirm the release workflow completed. For a release, verify the tag, download checksums, PyPI distribution hashes and clean installation of the exact published version. For a skipped release, confirm the build checks passed and no new version appeared. Treat any incomplete release as an open failure until resolved.
