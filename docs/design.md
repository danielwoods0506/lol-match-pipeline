# Design notes

Decisions made so far. Update this file when a decision changes.

## Questions

1. **Stomp rate:** how often is a game already lopsided at 15 minutes, and how often does the leading team win?
2. **Early surrender:** among teams behind by a similar margin at ~14 minutes, which factors are associated with surrendering early?

## Scope

| Item | Decision |
|---|---|
| Region | NA (`na1` platform, `americas` regional routing) |
| Queue | Ranked Solo/Duo only (queue id 420) |
| Patches | Limit to 1–2 recent patches so patch changes don't confound tier comparisons. The data covers public patches 26.23–26.24, which the match API reports as game versions 16.23–16.24 |
| Tier groups | `iron_emerald` (Iron–Emerald), `diamond_master` (Diamond–Master), `gm_challenger` (Grandmaster–Challenger) |
| Match tier label | Tier of the seed player the match was found through (known limitation: lobbies can mix tiers) |

## Sampling

- Within `iron_emerald`, sample players evenly per tier; otherwise Silver/Gold dominate.
- Master, Grandmaster and Challenger players come from the apex-league endpoints, not the per-division entries.
- Deduplicate on `matchId`. Expect many duplicates in `gm_challenger` (small player pool).
- **Pilot:** ~300 matches per group to validate the pipeline and measure the early-surrender rate.
- **Pilot finding:** with 42 players, `iron_emerald` yielded only 219 match IDs since 2026-12-01
  (lower tiers play fewer ranked games), versus 300+ for the other groups. Sample more players
  for that group (`--players-per-group 80 --groups iron_emerald`).
- **Target:** ~2,000 matches per group. Increase a group only if it has too few early-surrender games
  (aim for roughly 10–20 surrender cases per model feature).
- **Full run (2026-12-13):** 2,000 / 2,000 / 1,521 matches (diamond_master / gm_challenger /
  iron_emerald) in about 3.5 hours. `iron_emerald` gave ~3.5 match IDs per player, so it needs
  a top-up with more players (`--players-per-group 650 --groups iron_emerald`).

## Definitions

- **Remake:** game duration under 300 s. Excluded from both analyses, since remakes can carry the early-surrender flag.
- **Gold difference at 15:** team 100 total gold minus team 200 total gold, from the minute-15 timeline frame.
- **Stomp:** |gold difference at 15| ≥ threshold, reported at 3k / 5k / 8k rather than a single cut-off.
- **Early surrender:** a surrender (`gameEndedInSurrender`) that ended the game **between 15:00
  and 20:00**, remakes excluded. Riot's `gameEndedInEarlySurrender` flag is set only on remakes
  in current data, so the label is defined by time.
- **Surrender before 15:00** (`surrender_before_15`): flagged separately and excluded from early
  surrenders. A normal surrender vote opens at 15:00, so these need an AFK teammate or the
  end-game vote: "someone left / ruined game", not "one-sided game". 44 such games in the full run.
- **Full-run rates (15:00–20:00):** 6.4% iron_emerald (94 games), 7.2% diamond_master (142),
  10.8% gm_challenger (214). Surrenders cluster at minute 15 and again at 18–19, which fits a
  failed 15:00 vote followed by a re-vote after the cooldown.

## Data model

Built by `lolpipe-transform` (`src/lolpipe/transform/`); columns in [`data_dictionary.md`](data_dictionary.md).

- `fact_match` — one row per match (duration, patch, tier group, surrender flags, winner)
- `fact_team` — one row per team per match: Riot's end-of-game objective totals
- `fact_participant` — one row per player per match
- `fact_team_minute` — one row per team per timeline frame: gold, XP, CS, kills, deaths,
  structures, epic monsters, max deaths by one player (all cumulative). The extra end-of-game
  frame is flagged `is_final_frame` with a null `minute`, so each minute appears once.
- Later: `dim_champion`, `dim_patch`, and loading into Postgres

Participants are mapped to teams with `teamId` from match-v5, not by participant number.
Kills are credited by the victim's team, so executions by towers and minions count. Deaths to
neutral monsters (Baron, dragons, jungle camps) count as deaths but not as enemy kills, matching
Riot's team totals (found by the quality check on the full run: 82 → ~30 mismatching matches).

## Data quality

`lolpipe-quality` (`src/lolpipe/quality/checks.py`) runs 12 checks over uniqueness,
completeness, accuracy, validity and consistency, writes `quality_report.json`, and exits 1 on
any failure so a scheduled run can stop before analysis. The key accuracy check rebuilds each
team's end-of-game totals from timeline events and compares them with Riot's own totals
(`fact_team`). List of checks: [`data_dictionary.md`](data_dictionary.md#data-quality).

## Analysis 1 (done)

`src/lolpipe/analysis/stomps.py`, run with `lolpipe-analyze stomps`; outputs (aggregates only,
no player IDs) are committed under `results/analysis1/`.

- Sample: non-remake games with a 15:00 frame (5,821 of 6,000).
- Rates use 95% Wilson intervals; group differences use a chi-square test (df = 2, closed-form
  p-value, so no SciPy dependency).
- Robustness: the 5k stomp rate moves by up to ~3.5 points between patches 26.23 and 26.24
  within a group. Grandmaster–Challenger is highest in both patches, but Iron–Emerald and
  Diamond–Master swap places, which supports reading the group differences as small.

## Analysis 2 (done)

`src/lolpipe/analysis/surrender.py`, run with `lolpipe-analyze surrender`; outputs under
`results/analysis2/`.

- Unit: the team behind in gold at 14:00, one per game (97% of early surrenders come from that
  team). Games that ended before 15:00, remakes and pre-15:00 surrenders are excluded.
- Features at 14:00 only: gold deficit, change in deficit since 10:00, kill / tower / dragon /
  void-grub deficits, most deaths by one player, tier group.
- Logistic regression fitted with numpy IRLS (`analysis/logit.py`), Wald 95% intervals reported
  as odds ratios. Two models: gold + tier, and all features.

## Warehouse and orchestration

- **Postgres** (`src/lolpipe/load/`): schema `lol` with `dim_tier_group`, `dim_patch` and the four
  fact tables; primary and foreign keys, CHECK constraints (team IDs, final frame ⇔ null minute),
  and a partial unique index on (minute, match_id, team_id). Loads COPY into a temp staging table
  and upsert, so they are idempotent; each run is logged in `lol.load_run`. `platform` is taken
  from the match ID prefix so several regions can share one warehouse.
- **SQL views** `v_leads_at_15`, `v_stomp_rates`, `v_surrender_rates` reproduce the analysis
  numbers in SQL; on the NA data they match the Python results exactly.
- **Airflow 3** (`airflow/dags/lol_pipeline.py`): one DAG, collect → transform → quality → load →
  two analyses. Step definitions live in `lolpipe.orchestration` so they are tested without
  Airflow. Collection uses `--add-per-group` so a scheduled run keeps adding recent games instead
  of stopping at a fixed total. `collect` and `quality` never retry (an expired key or a failed
  check needs a person).
- Verified on 2026-12-14 with Airflow 3.4.1: the DAG imports cleanly and every task except
  `collect` ran through `airflow tasks test` on the real data and a local Postgres 16.

## Multiple servers

- `SERVERS` in `config.py` maps `na` / `kr` / `euw` to Riot routing (`na1`/`americas`,
  `kr`/`asia`, `euw1`/`europe`). Every command takes `--server`.
- NA keeps the original layout (`data/`, `results/`) so existing data needs no migration; other
  servers use `data/<server>/` and `results/<server>/`.
- `fact_match.platform` comes from `info.platformId` (fallback: match-ID prefix).
- `lolpipe-analyze regions` runs analyses 1 and 2 per server with the same definitions and puts
  them side by side (`results/regions/`). Same sampling plan per server: 2,000 matches per tier
  group since 2026-12-01.

## Analysis rules

- Surrender features use only values from **before** the surrender (minute-14 snapshot). No end-of-game stats (data leakage).
- Report associations, not causes.
- Expect class imbalance in the surrender label.

## Collector

Runs on the **home desktop** (decided 2026-12-12). Code lives in `src/lolpipe/ingest/`.

- **Steps:** `sample` (players per tier) → `discover` (match IDs per player) → `download`
  (match + timeline). `run` does all three.
- **Rate limits:** one client-side limiter per routing host (`na1`, `americas`), defaulting to
  development-key limits; HTTP 429 waits for `Retry-After`; 5xx and network errors retry with backoff.
- **Resumable:** state lives in `data/collector.sqlite`. Players and match IDs are inserted once;
  raw files are written atomically; finished matches are never fetched again.
  401/403 (expired dev key) stops the run with instructions.
- **Balanced:** downloads take one match per tier group in turn, so a stopped run still has
  similar counts per group.
- **Duplicates:** a match keeps the tier group of the first player it was found through;
  later sightings increment `seen_count` (reported by `status`).
- **Raw layout:** `data/raw/matches/<matchId>.json.gz`, `data/raw/timelines/<matchId>.json.gz`.
- **Known limitation:** players are sampled from the first league pages of each division,
  which may not be a uniform sample of the division.

## Open decisions

- None right now.
