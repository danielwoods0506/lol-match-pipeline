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

## Results

### Analysis 1: how often is a game already decided at 15 minutes?

6,000 NA ranked solo games (2,000 per tier group, patches 16.23–16.24); 5,821 reached 15:00.
Full tables: [`results/analysis1/summary.md`](results/analysis1/summary.md).

![Share of one-sided games at 15 minutes](results/analysis1/stomp_rates.png)

![Win rate of the team ahead at 15 minutes](results/analysis1/leader_win_curve.png)

- **About 1 in 5 games is one-sided at 15:00 in every tier group.** 19–22% of games have a
  gold lead of 5k or more. Grandmaster–Challenger is slightly higher at every threshold, but the
  differences are small (5k: p = 0.057; 8k: p = 0.20).
- **The lead decides the game at every skill level.** A 5k+ lead wins 88–94% of the time, an 8k+
  lead 96–100%. Teams 5k+ behind come back in only 5–7% of games.
- **Small leads may matter more at the top.** With a lead under 1k, the team ahead wins 52%
  in Iron–Emerald but 58% in Grandmaster–Challenger. The intervals overlap, so this is a hint, not
  a finding.
- **Gold scales are comparable across tiers** (median total gold at 15:00 is 54–57k), so the same
  thresholds can be used for every group.
- **Link to analysis 2:** one-sided games are about equally common across tiers, but early
  surrenders (15:00–20:00) are not: 6.4% in Iron–Emerald, 7.2% in Diamond–Master, 10.8% in
  Grandmaster–Challenger. Next question: given the same deficit, are top players quicker to
  surrender?

Reproduce: `pip install -e ".[analysis]"` then `lolpipe-analyze stomps`.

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

On Windows (PowerShell), activate the virtual environment with `.venv\Scripts\Activate.ps1`
and copy the env file with `copy .env.example .env`.

## Running the collector

The collector runs on the home desktop. It samples players evenly per tier, collects their
ranked solo match IDs, then downloads each match and its timeline to `data/raw/`.
Progress is saved in `data/collector.sqlite`, so it can be stopped at any time
(Ctrl+C, key expiry, restart) and the same command picks up where it left off.

```bash
# Pilot: ~300 matches per tier group, only games since the given date
lolpipe-collect run --target-per-group 300 --since 2026-12-01

# Check progress (works from another terminal while it runs)
lolpipe-collect status

# Full run later: raise the target; already-downloaded matches are skipped
lolpipe-collect run --target-per-group 2000 --since 2026-12-01
```

- Development keys expire every 24 hours. When that happens the collector stops with a
  message; put the new key in `.env` and run the same command again.
- Keep the computer from sleeping during long runs (Windows: Settings → Power; macOS:
  prefix the command with `caffeinate -i`).
- Logs go to `data/collector.log`.

## Building the tables

```bash
lolpipe-transform
```

Reads every downloaded match and writes `fact_match`, `fact_team`, `fact_participant` and
`fact_team_minute` as Parquet files in `data/processed/`. Columns are described in
[`docs/data_dictionary.md`](docs/data_dictionary.md).

## Checking data quality

```bash
lolpipe-quality
```

Runs 12 checks (duplicates, missing players or minutes, timeline totals vs Riot's own totals,
invalid values, contradictory labels), prints PASS/FAIL for each and writes
`data/processed/quality_report.json`. Exits with status 1 if any check fails.

## Status

- [x] Project skeleton, config, CI
- [x] Collector: tier-stratified player sampling → match IDs → match + timeline download
- [x] Pilot run (300 matches per group) and full run (2,000 / 2,000 / 1,521)
- [x] Transform: raw JSON → Parquet fact tables (`fact_match`, `fact_team`, `fact_participant`, `fact_team_minute`)
- [x] Data-quality checks (`lolpipe-quality`)
- [ ] Load into Postgres star schema
- [x] Analysis 1: stomp rate by tier group (`lolpipe-analyze stomps`)
- [ ] Analysis 2: early-surrender patterns
- [ ] Airflow DAG, Terraform for cloud resources

Design decisions are recorded in [`docs/design.md`](docs/design.md).
