# lol-match-pipeline

An end-to-end data pipeline on League of Legends ranked match data, built to answer two
player-experience questions:

1. **How often are games one-sided ("stomps") from early on?**
   Measured by the team gold difference at 15 minutes, and how often the team that's ahead goes on to win.
2. **What do games that end in an early surrender have in common?**
   Among teams that were behind by a similar amount, why did some surrender early while others played on?

Both questions are compared across three tier groups: **Iron–Emerald**, **Diamond–Master**
and **Grandmaster–Challenger**.

## Architecture (planned)

```
Riot API (league-v4, match-v5 + timeline)
        │  Python collector (rate-limited, resumable)
        ▼
Raw JSON  ──►  Parquet (object storage)
        │  transform (PySpark / SQL)
        ▼
Postgres star schema  (fact_match, fact_participant, fact_team_minute, dim_*)
        │  data-quality checks (completeness, accuracy, timeliness, duplicates)
        ▼
Analysis notebooks + charts
```

Orchestrated with Airflow, packaged with Docker, tested in GitHub Actions CI.

## Setup

```bash
git clone https://github.com/danielwoods0506/lol-match-pipeline.git
cd lol-match-pipeline
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # then put your Riot API key in .env
docker compose up -d        # local Postgres
pytest
```

Get a development key at <https://developer.riotgames.com>. Never commit `.env`.

## Status

- [x] Project skeleton, config, CI
- [ ] Collector: tier-stratified player sampling → match IDs → match + timeline download
- [ ] Raw → Parquet storage
- [ ] Star schema + `fact_team_minute` transform
- [ ] Data-quality checks
- [ ] Analysis 1: stomp rate by tier group
- [ ] Analysis 2: early-surrender patterns
- [ ] Airflow DAG, Terraform for cloud resources

Design decisions are recorded in [`docs/design.md`](docs/design.md).
