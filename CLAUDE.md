# quarry-kb

Python package; specification in `SPEC.md`, contribution rules in `CONTRIBUTING.md`.
This repository is public: keep personal details, hostnames and secrets out of every file.

## Checks
These are the CI gates. Run them before calling work done, and show the output:
```bash
uv run --extra dev ruff check .
uv run --extra dev --extra all python -m coverage run -m pytest -q
uv run --extra dev --extra all python -m coverage report --fail-under=90
uv build
```
The live integration test is opt-in: `uv run --extra dev --extra all python -m pytest -m integration -q`.

## Session files

- `FACTS.md`: long-lived facts not recorded elsewhere. Read it at the start, and add a fact in the same turn André states it.
- `TASKS.md`: the task list for multi-step work in progress. Keep it current.
- `HANDOFF.md`: read it at the start; rewrite it when André says "wrap up" or a long session ends.
