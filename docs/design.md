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
| Patches | Limit to 1–2 recent patches so patch changes don't confound tier comparisons |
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

## Definitions

- **Remake:** game duration under 300 s. Excluded from both analyses, since remakes can carry the early-surrender flag.
- **Gold difference at 15:** team 100 total gold minus team 200 total gold, from the minute-15 timeline frame.
- **Stomp:** |gold difference at 15| ≥ threshold, reported at 3k / 5k / 8k rather than a single cut-off.
- **Early surrender:** a surrender (`gameEndedInSurrender`) that ended the game **before 20:00**,
  remakes excluded. Changed 2026-12-13 after the pilot: across the first ~250 non-remake
  games, Riot's `gameEndedInEarlySurrender` flag was set only on remakes, while real surrenders
  already happen from 15:00 (the most common surrender minute was 15). Early-surrender rate in
  the pilot so far: about 6% (diamond_master), 9% (iron_emerald), 12% (gm_challenger).

## Data model

Built by `lolpipe-transform` (`src/lolpipe/transform/`); columns in [`data_dictionary.md`](data_dictionary.md).

- `fact_match` — one row per match (duration, patch, tier group, surrender flags, winner)
- `fact_participant` — one row per player per match
- `fact_team_minute` — one row per team per minute: gold, XP, CS, kills, deaths, structures,
  epic monsters, max deaths by one player (all cumulative)
- Later: `dim_champion`, `dim_patch`, and loading into Postgres

Participants are mapped to teams with `teamId` from match-v5, not by participant number.
Kills are credited by the victim's team, so executions count.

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
