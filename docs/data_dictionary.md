# Data dictionary

Tables produced by `lolpipe-transform` in `data/processed/` (Parquet).
Built from `data/raw/` for every match the collector marked `done`.

## fact_match — one row per match

| Column | Type | Meaning |
|---|---|---|
| `match_id` | str | Riot match ID, e.g. `NA1_5697841132`. Primary key. |
| `tier_group` | str | `iron_emerald`, `diamond_master` or `gm_challenger`: the group of the player the match was found through. |
| `seed_tier` | str | That player's tier, e.g. `GOLD`. |
| `queue_id` | int | 420 = Ranked Solo/Duo. |
| `game_version` | str | Full client version, e.g. `16.24.846.9498`. |
| `patch` | str | Major.minor patch, e.g. `16.24`. |
| `game_start_ms` | int | Game start, Unix epoch milliseconds. |
| `game_duration_s` | int | Game length in seconds. |
| `winning_team_id` | int | 100 (blue) or 200 (red). |
| `is_remake` | bool | `game_duration_s < 300`. Exclude from analyses. |
| `ended_in_surrender` | bool | The game ended by surrender (remakes excluded). |
| `ended_in_early_surrender` | bool | Surrender that ended the game before 20:00. |
| `surrendering_team_id` | int / null | The team that surrendered (the losing team). Null if no surrender. |
| `riot_early_surrender_flag` | bool | Riot's raw `gameEndedInEarlySurrender`. In current data it only marks remakes, so don't use it for analysis. |

## fact_participant — one row per player per match

Primary key: (`match_id`, `participant_id`). Foreign key `match_id` → `fact_match`.

| Column | Meaning |
|---|---|
| `participant_id` | 1–10 within the match. |
| `team_id` | 100 or 200, taken from the match data (not assumed from `participant_id`). |
| `puuid` | Riot's player ID. |
| `champion_name`, `team_position` | Champion and role (`TOP`, `JUNGLE`, `MIDDLE`, `BOTTOM`, `UTILITY`). |
| `win` | Whether this player's team won. |
| `kills`, `deaths`, `assists` | End-of-game totals. |
| `gold_earned`, `minions_killed`, `jungle_minions_killed`, `vision_score`, `champ_level`, `damage_to_champions` | End-of-game totals. |

## fact_team_minute — one row per team per timeline frame

Primary key: (`match_id`, `team_id`, `minute`). Frames are about one minute apart; the last
frame is the end of the game. Every counter is **cumulative up to the frame's timestamp**.

| Column | Meaning |
|---|---|
| `minute` | Frame time rounded to the nearest minute. |
| `timestamp_ms` | Exact frame time since game start. |
| `total_gold`, `total_xp`, `cs` | Sum over the team's 5 players (`cs` = lane + jungle minions). |
| `kills` | Enemy champions killed. Includes executions (killed by a tower or minion), so it matches Riot's team champion-kill count, which can be 1–2 higher than the sum of player kills. |
| `deaths` | The other team's `kills`. |
| `max_player_deaths` | The most deaths by any single player on the team so far. Used to test whether one struggling player is linked to early surrenders. |
| `towers_destroyed`, `inhibitors_destroyed`, `plates_destroyed` | Enemy structures destroyed. |
| `dragons`, `heralds`, `grubs`, `barons` | Epic monsters taken. |

### Validation on real data

On a 24-match sample from the pilot run, the final-frame values of `kills`, `towers_destroyed`,
`inhibitors_destroyed`, `dragons`, `heralds`, `grubs` and `barons` matched Riot's end-of-game
team objectives exactly for every team, and all cumulative counters never decreased.
