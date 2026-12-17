# lol-match-pipeline

An end-to-end data pipeline on League of Legends ranked games: it collects matches from the
Riot API, turns raw JSON into tested Parquet fact tables, gates them with data-quality checks,
and uses them to answer two player-experience questions across skill tiers:

1. **How often is a game already decided at 15 minutes?**
2. **When a team is behind, what goes with surrendering early?**

**Key findings** (12,000 ranked solo games: 6,000 NA + 6,000 KR, 2,000 per tier group each):

- About **1 in 5 games** has a 5k+ gold lead at 15:00, at every skill level, and that lead wins
  **~94%** of the time, on both servers.
- At the **same gold deficit**, Grandmaster–Challenger teams are **1.7× (NA) to 2.6× (KR) as
  likely** (odds) to surrender early as Iron–Emerald teams.
- **KR teams surrender early about twice as often as NA teams** at the same deficit and tier
  (odds ratio 2.0×), although leads are just as decisive on both servers.
- Early surrenders follow the **trend** (deficit growing, kills lost), not one player dying
  repeatedly.

| | |
|---|---|
| **Data** | 12,000 matches (NA + KR) + minute-by-minute timelines · 3 tier groups · patches 26.23–26.24 · ~700k team-minute rows |
| **Stack** | Python 3.11+, requests, SQLite (collector state), pandas, Parquet (pyarrow), PostgreSQL 16, Apache Airflow 3, Docker, numpy, matplotlib |
| **Engineering** | Rate-limited resumable collector · pure-function transforms · 12 data-quality checks · idempotent Postgres loads · Airflow DAG · multi-region · 83 tests (incl. against real Postgres in CI) |

## Pipeline

```mermaid
flowchart LR
    subgraph collect["1 · Collect  (lolpipe-collect)"]
        A["Riot API<br/>league-v4 · match-v5 · timeline"] --> B["Rate limiter<br/>per routing host, 429 backoff"]
        B --> C[("SQLite state<br/>players · match IDs · status")]
        B --> D["Raw JSON.gz<br/>data/raw/"]
    end
    subgraph transform["2 · Transform  (lolpipe-transform)"]
        D --> E["Pure parsers<br/>match · teams · timeline"]
        E --> F[("Parquet fact tables<br/>data/processed/")]
    end
    subgraph quality["3 · Quality gate  (lolpipe-quality)"]
        F --> G{"12 checks<br/>pass?"}
    end
    subgraph load["4 · Load  (lolpipe-load)"]
        G -- yes --> K[("Postgres warehouse<br/>schema lol · keys · SQL views")]
    end
    subgraph analyze["5 · Analyze  (lolpipe-analyze)"]
        F --> H["Stats + models<br/>Wilson CI · chi-square · logistic"]
        H --> I["results/<br/>CSV · charts · summary.md"]
    end
    G -- no --> J["quality_report.json<br/>exit code 1"]
```

The whole chain runs as one Airflow DAG (`lol_match_pipeline`), on demand or daily; see
[Orchestration](#orchestration-postgres--airflow).

| Stage | What it does | Key design choices |
|---|---|---|
| **Collect** | Samples players evenly per tier, gathers their ranked match IDs, downloads match + timeline | One sliding-window limiter per routing host; `Retry-After` on 429; SQLite checkpoint so any stop (key expiry, Ctrl+C, reboot) resumes; round-robin downloads keep tier groups balanced; atomic file writes |
| **Transform** | Raw JSON → 4 Parquet tables | Parsing is pure functions (no I/O) so every rule is unit-tested; teams mapped from match data, never assumed from participant number; one row per team per minute, with the end-of-game frame flagged separately |
| **Quality gate** | 12 checks: uniqueness, completeness, accuracy, validity, consistency | Rebuilds end-of-game totals from timeline events and compares them with Riot's own totals; JSON report; non-zero exit so a scheduled run stops before loading |
| **Load** | Parquet → Postgres star schema (`lol.fact_*`, `lol.dim_*`) plus analysis views | COPY into a staging table, then `INSERT … ON CONFLICT DO UPDATE`, so re-runs never duplicate; primary/foreign keys and CHECK constraints; every run logged in `lol.load_run` |
| **Analyze** | Two analyses with charts and generated summaries | Statistics without SciPy (Wilson intervals, chi-square, logistic regression by IRLS); only values from *before* a surrender are used as features |

### Data model

```mermaid
erDiagram
    fact_match ||--|{ fact_team : "2 teams"
    fact_match ||--|{ fact_participant : "10 players"
    fact_team ||--|{ fact_team_minute : "1 row per minute"
    fact_match {
        string match_id PK
        string tier_group
        string patch
        int game_duration_s
        int winning_team_id
        bool ended_in_early_surrender
        bool surrender_before_15
    }
    fact_team {
        string match_id PK
        int team_id PK
        bool win
        int kills
        int towers_destroyed
        int dragons
    }
    fact_participant {
        string match_id PK
        int participant_id PK
        int team_id
        string champion_name
        int kills
        int deaths
    }
    fact_team_minute {
        string match_id PK
        int team_id PK
        int frame_index PK
        int minute
        int total_gold
        int kills
        int deaths
        int max_player_deaths
    }
```

All columns: [`docs/data_dictionary.md`](docs/data_dictionary.md).

## What the data-quality checks caught

Three problems that would have silently skewed the results, found by checking the data rather
than assuming the API means what its field names say:

1. **Riot's "early surrender" flag doesn't mark early surrenders.** In the pilot,
   `gameEndedInEarlySurrender` was true only on remakes, never on real surrenders (which start
   at 15:00). Early surrender is now defined by time (15:00–20:00), and surrenders before 15:00
   (AFK teammate or end-game vote) are flagged separately.
2. **The 15-minute snapshot could appear twice.** Riot sends one timeline frame per minute plus
   one at the moment the game ends; a game ending at 15:20 produced two "minute 15" rows, exactly
   where analysis 2 looks. Caught while designing the uniqueness check; the end-of-game frame is
   now flagged with no minute.
3. **Riot's team kill count leaves out deaths to monsters.** The accuracy check failed on 82 of
   6,000 matches, all on kill counts. Tracing the extra kills showed champions killed by Baron, a
   dragon or a jungle camp: Riot doesn't credit those to the enemy team, while tower and minion
   executions do count. After the fix, 30 matches (0.5%) remain off by one kill (one by two),
   deaths with mixed monster and champion damage; the check allows that small, documented
   tolerance.

## Results

### Analysis 1: how often is a game already decided at 15 minutes?

6,000 NA ranked solo games (2,000 per tier group, patches 26.23–26.24); 5,821 reached 15:00.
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
  Grandmaster–Challenger.

### Analysis 2: what goes with an early surrender?

Unit: the team behind in gold at 14:00 (one per game, 5,822 games). Outcome: that team
surrendered between 15:00 and 20:00. Every feature is measured at 14:00, before the first vote.
Full tables: [`results/analysis2/summary.md`](results/analysis2/summary.md).

![Early-surrender rate by gold deficit](results/analysis2/surrender_curve.png)

![Odds ratios for an early surrender](results/analysis2/odds_ratios.png)

- **Grandmaster–Challenger players give up sooner at the same deficit.** Controlling for the gold
  deficit, their odds of an early surrender are 1.7× those of Iron–Emerald (95% CI 1.3–2.2).
  Diamond–Master is not clearly different (1.2×, CI 0.9–1.5). The gap is widest at 3–6k behind:
  13–31% of GM–Challenger teams surrender there versus 5–19% in the other groups.
- **The trend matters, not just the size of the deficit.** Each extra 1k of deficit gained
  between 10:00 and 14:00 raises the odds by 1.3×, and each kill behind by 1.16×, on top of the
  current gold deficit. Being behind on dragons also counts (1.12× per dragon).
- **One player feeding is not what drives it.** Once the team's kill deficit is in the model, the
  most deaths by a single player shows no association (0.93×, CI 0.85–1.02). Towers and void
  grubs don't add anything either.
- **Surrendering is mostly realistic, but not always.** Teams 5k+ behind that played on won only
  0–12% of the time. At 3–4k behind, though, teams that played on still won about 1 in 5 games,
  and 13% of GM–Challenger teams surrendered there anyway.

### Region comparison: NA vs KR

Same definitions, 6,000 KR games collected the same way (2,000 per tier group, since
2026-12-01). Both servers passed all 12 quality checks. Full tables:
[`results/regions/summary.md`](results/regions/summary.md); KR's own analyses are in
[`results/kr/`](results/kr/).

![Early-surrender rate by server and tier group](results/regions/surrender_rates.png)

![GM–Challenger odds ratio by server](results/regions/tier_odds_ratios.png)

| | NA | KR |
|---|---|---|
| Games with a 5k+ lead at 15:00 | 19–22% | 22–26% |
| Team ahead by 5k+ wins | 94% | 94% |
| Early surrender, team behind at 14:00 (Iron–Emerald / Diamond–Master / GM–Challenger) | 6% / 7% / 10% | 11% / 13% / 22% |
| GM–Challenger vs Iron–Emerald, same deficit | 1.7× (1.3–2.2) | 2.6× (2.1–3.2) |

- **KR gives up about twice as readily.** In one model over both servers, a KR team behind at
  14:00 has 2.0× the odds of an early surrender (95% CI 1.7–2.3) compared with an NA team with
  the same gold deficit and tier.
- **It isn't because KR games are more hopeless.** KR does have somewhat more one-sided games,
  but a 5k+ lead wins 94% on both servers, and comebacks from 5k+ behind are similar (5–7%).
- **The tier pattern repeats and is stronger on KR.** GM–Challenger's odds of surrendering early
  are 2.6× Iron–Emerald's on KR (1.7× on NA), and Diamond–Master is also clearly higher on KR
  (1.3×).
- **The other patterns hold too.** On KR, as on NA, a growing deficit and kills lost go with
  surrendering, and the most deaths by one player shows no association (1.00×). At 3–4k behind,
  13% of KR teams surrender although teams that play on win 21%.

### Why it matters for players

One-sided games are about equally common at every skill level, but how players respond to them
is not: top players leave sooner, KR players leave sooner than NA players, and both react to
momentum (kills and gold slipping away) more than to any single teammate. Games surrendered at a 3–4k deficit, which still win about 1 in 5
when played out, are where a nudge (for example, showing comeback odds before a vote) could
change the outcome.

### Limitations

- Associations, not causes.
- A match's tier is the tier of the player it was found through; lobbies can mix tiers.
- Two servers (NA, KR), two patches (26.23–26.24), December 2026. The patch mix differs a little
  (KR has more 26.24 games). The match API reports these patches as game versions 16.23 and
  16.24; the `patch` column keeps the API value.
- The surrender model sees only the team-level state at 14:00, not chat, pings or the vote itself.

## Orchestration (Postgres + Airflow)

`docker compose up -d --build` starts two containers:

- **warehouse**: Postgres 16 with the `lol` schema (created on first load).
- **airflow**: Airflow 3 (`airflow standalone`) with the lolpipe commands installed and the
  `lol_match_pipeline` DAG, at <http://localhost:8080> (local only, no login).

```mermaid
flowchart LR
    collect --> transform --> quality --> load --> analyze_stomps
    load --> analyze_surrender
```

| Task | Command | Notes |
|---|---|---|
| `collect` | `lolpipe-collect run --add-per-group N --since <run date − lookback>` | Adds N new matches per tier group; no retry, so an expired key fails fast |
| `transform` | `lolpipe-transform` | Rebuilds the Parquet tables |
| `quality` | `lolpipe-quality` | Any failed check stops the run before loading |
| `load` | `lolpipe-load` | Idempotent upsert + views |
| `analyze_*` | `lolpipe-analyze stomps` / `surrender` | Writes `results/` |

The steps are defined once in `src/lolpipe/orchestration.py` and unit-tested; the DAG file only
turns them into tasks. Parameters (`add_per_group`, `lookback_days`) can be changed when
triggering a run.

**First run.** Switch the DAG on, press **Trigger**, and set `add_per_group` = 100 for a small run
(about 15 minutes, mostly downloading).

![All six tasks of the DAG succeeded](docs/images/airflow_run.png)

*A full run on EUW (`add_per_group` = 100) in Docker on a Windows PC: 11 min 40 s, of which
11 min 10 s is downloading within Riot's rate limit.*

**Where the data is.** Airflow keeps its own data in a Docker volume (`lolpipe-data`), separate from
`data/` on your computer: SQLite (the collector's state) is unreliable on a Windows folder
mounted into a container, and thousands of small files are slow there. Only
`results/` is shared. To start from games you already have:
`docker compose cp data/. airflow:/opt/lolpipe/data/`, then
`docker compose exec -u root airflow chown -R airflow:root /opt/lolpipe/data`.

**New API key.** Containers read `.env` when they are created, so after changing the key run
`docker compose up -d` again.

**Daily runs.** Off by default, because development keys expire every 24 hours and Airflow starts
a run as soon as a scheduled DAG is switched on. With a personal key, set
`LOLPIPE_SCHEDULE=@daily` in `.env`.

The warehouse can be queried directly, for example the analysis-1 numbers in SQL:

```sql
SELECT platform, tier_group, games, rate_5k, leader_win_rate_5k
FROM lol.v_stomp_rates ORDER BY tier_order;
```

## Other regions (KR, EUW)

Every command takes `--server na|kr|euw`. NA data stays in `data/`; other servers get their own
folder (`data/kr/`, `data/euw/`) and results folder (`results/kr/…`). Riot rate limits apply per
region, so KR and EUW can be collected at the same time in two terminals.

```bash
lolpipe-collect run --server kr --target-per-group 2000 --since 2026-12-01 --players-per-group 650
lolpipe-transform --server kr
lolpipe-quality --server kr

# side by side: stomp rates, early-surrender rates, GM–Challenger odds ratio per server
lolpipe-analyze regions --servers na kr euw        # writes results/regions/
```

The warehouse keeps every server in the same tables (`platform` column), and the SQL views group
by it. The Airflow DAG has a `server` parameter.

## Quick start

```bash
git clone https://github.com/danielwoods0506/lol-match-pipeline.git
cd lol-match-pipeline
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[dev,analysis]"
pytest                                                # 78 tests (5 need Postgres), no network or key
```

To collect your own data, get a development key at <https://developer.riotgames.com>, then
`cp .env.example .env` (Windows: `copy .env.example .env`) and put the key in `.env`.
Never commit `.env`.

```bash
# 1. Collect: matches per tier group since a date (resumable; re-run the same command after any stop)
lolpipe-collect run --target-per-group 2000 --since 2026-12-01
lolpipe-collect status                     # progress per tier group

# 2. Transform raw JSON into Parquet tables in data/processed/
lolpipe-transform

# 3. Check data quality (exit code 1 on failure, report in data/processed/quality_report.json)
lolpipe-quality

# 4. Load into Postgres (needs `docker compose up -d warehouse` and DATABASE_URL in .env)
lolpipe-load

# 5. Run the analyses (results/analysis1, results/analysis2)
lolpipe-analyze stomps
lolpipe-analyze surrender
```

Collector notes:

- Development keys expire every 24 hours. The collector stops with a message; put the new key in
  `.env` and run the same command again.
- At development-key limits it downloads about 1,500 matches an hour. Keep the computer awake
  during long runs (macOS: prefix the command with `caffeinate -i`).
- Lower tiers play fewer ranked games; if a group falls short, raise `--players-per-group`
  for that group (`--groups iron_emerald`).
- Logs go to `data/collector.log`.

## Repository layout

```
src/lolpipe/
  config.py            settings from .env, tier groups, label thresholds
  ingest/              Riot client, rate limiter, SQLite state, raw storage, collector CLI
  transform/           pure parsers (parse.py) and table build (build.py)
  quality/             data-quality checks and CLI
  load/                Postgres loader, schema.sql, views.sql
  analysis/            statistics, logistic regression, analyses, charts, CLI
  orchestration.py     pipeline steps and order (used by the Airflow DAG)
airflow/dags/          the Airflow DAG
docker/                Airflow image (lolpipe installed)
tests/                 unit and end-to-end tests against a fake API and synthetic matches
docs/
  design.md            decisions, definitions and how they changed
  data_dictionary.md   every column, plus the quality checks
results/               analysis outputs (aggregates only, no player IDs)
```

## Next steps

- Rerun the published analyses on the larger sample (23,890 games collected; the results above use
  12,000).
- Request a personal API key for unattended collection.
