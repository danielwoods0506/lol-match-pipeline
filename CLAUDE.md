# Project context for Claude

Portfolio project for a data engineering internship application (Riot Games, Summer 2027).
The owner works across a MacBook and a desktop and assigns tasks remotely, so everything
needed to continue the work must live in this repository.

- Goals, scope and definitions: `docs/design.md`. Read it before changing analysis logic, and update it when a decision changes.
- Reply to the owner in Korean. Code, comments, commit messages, README and docs are in English.
- Python 3.11+, `src/` layout, package `lolpipe`. Lint with `ruff`, test with `pytest`.
- Work on a feature branch and open a pull request; don't push to `main` directly.
- Never commit secrets. The Riot API key lives only in `.env` (git-ignored) or in the runtime environment.
- Don't commit downloaded data; `data/` is git-ignored.
