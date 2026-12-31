# Contributing

1. Branch from `main`; keep changes focused and tested.
2. Python standard library only — no new third-party dependencies
   without a documented security review.
3. Run tests: `PYTHONPATH=src python -m unittest discover -s tests`
   on Python 3.11 and 3.12.
4. Never commit secrets, keys, or patient data. Security-sensitive
   changes need tests for the boundary they touch.
5. Dari UI text is RTL; keep drug names/doses in Latin script.
