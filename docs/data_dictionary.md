# Data dictionary

Tables produced by `lolpipe-transform` in `data/processed/` (Parquet).
Built from `data/raw/` for every match the collector marked `done`, and checked by
`lolpipe-quality` (see [Data quality](#data-quality)).

## fact_match — one row per match

| Column | Type | Meaning |
|---|---|---|
| `match_id` | str | Riot match ID, e.g. `NA1_5697841132`. Primary key. |
| `tier_group` | str | `iron_emerald`, `diamond_master` or `gm_challenger`: the group of the player the match was found through. |
| `seed_tier` | str | That player's tier, e.g. `GOLD`. |
| `queue_id` | int | 420 = Ranked Solo/Duo. |
| `game_version` | str | Full client version, e.g. `16.24.846.9498`. |
| `patch` | str | Major.minor of the API game version, e.g. `16.24`. This is public patch **26.24**: Riot's patch notes use a year-based name, and only the major number differs (see `config.public_patch_name`). |
| `game_start_ms` | int | Game start, Unix epoch milliseconds. |
| `game_duration_s` | int | Game length in seconds. |
| `winning_team_id` | int | 100 (blue) or 200 (red). |
| `is_remake` | bool | `game_duration_s < 300`. Exclude from analyses. |
| `ended_in_surrender` | bool | The game ended by surrender (remakes excluded). |
| `ended_in_early_surrender` | bool | Surrender that ended the game between 15:00 and 20:00, when the normal surrender vote is open. **The label for analysis 2.** |
| `surrender_before_15` | bool | Surrender before 15:00. Only possible with an AFK teammate or the end-game vote, so these are "someone left / ruined game" cases, not one-sided games. Kept out of `ended_in_early_surrender`. |
| `surrendering_team_id` | int / null | The team that surrendered (the losing team). Null if no surrender. |
| `riot_early_surrender_flag` | bool | Riot's raw `gameEndedInEarlySurrender`. In current data it only marks remakes, so don't use it for analysis. |
| `ended_by_behavior_vote` | bool | Riot's `gameEndedInIGNBSurrender`. Riot doesn't document it; IGNB most likely means in-game negative behavior, i.e. the end-game vote against a disruptive teammate (patch 26.10). That team is recorded as the loser. Not counted in `ended_in_surrender`. Can also be true for remakes. Rare: 43 of 23,890 games. |

Games that were stopped without a winner (`endOfGameResult` = `Abort_AntiCheatExit`: both teams
marked as losing) are left out of every table. The transform logs their IDs. 1 of 23,890 so far.

## fact_team — one row per team per match

Primary key: (`match_id`, `team_id`). Riot's own end-of-game totals (`info.teams[].objectives`).
Column names match `fact_team_minute`, so the last timeline frame can be checked against them.

| Column | Meaning |
|---|---|
| `win` | Whether the team won. |
| `kills` | Champion kills, including executions by towers/minions, excluding deaths to neutral monsters. |
| `towers_destroyed`, `inhibitors_destroyed` | Enemy structures destroyed. |
| `dragons`, `heralds`, `grubs`, `barons` | Epic monsters taken. |
| `first_blood`, `first_tower` | Whether the team got the first kill / first tower. |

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

Primary key: (`match_id`, `team_id`, `frame_index`). Riot sends one frame per minute plus one
extra frame at the moment the game ended (e.g. 15:20). Every counter is **cumulative up to the
frame's timestamp**.

| Column | Meaning |
|---|---|
| `frame_index` | 0, 1, 2, … in order. |
| `minute` | 0, 1, 2, … for regular frames; **null on the final frame**, so "the state at minute 15" is always a single row per team. Unique per (`match_id`, `team_id`) among regular frames. |
| `is_final_frame` | True for the end-of-game frame. Use it for end-of-game state. |
| `timestamp_ms` | Exact frame time since game start. |
| `total_gold`, `total_xp`, `cs` | Sum over the team's 5 players (`cs` = lane + jungle minions). |
| `kills` | Enemy champions killed. Includes executions by towers and minions, but **not deaths to neutral monsters** (Baron, dragons, jungle camps), matching how Riot counts team kills. Can be 1–2 higher than the sum of player kills. |
| `deaths` | Every death of this team's champions, **including** deaths to neutral monsters. So `deaths` can be higher than the other team's `kills`. |
| `max_player_deaths` | The most deaths by any single player on the team so far. Used to test whether one struggling player is linked to early surrenders. |
| `towers_destroyed`, `inhibitors_destroyed`, `plates_destroyed` | Enemy structures destroyed. |
| `dragons`, `heralds`, `grubs`, `barons` | Epic monsters taken. |

## Data quality

`lolpipe-quality` runs these checks and writes `data/processed/quality_report.json`
(exit code 1 if any check fails):

| Category | Check | What it guards against |
|---|---|---|
| uniqueness | `unique_match_id` | the same match counted twice |
| uniqueness | `unique_team_minute` | duplicate frames, or two rows for the same minute |
| completeness | `tables_cover_same_matches` | a match missing from one table, or orphan rows |
| completeness | `ten_players_two_teams` | missing or duplicated players or teams |
| completeness | `timeline_no_gaps` | missing minutes in a timeline |
| completeness | `timeline_reaches_game_end` | a timeline that stops before the game ended |
| accuracy | `final_frame_matches_riot` | structure and epic-monster counters rebuilt from events disagreeing with Riot's totals (must match exactly) |
| accuracy | `kills_match_riot` | kill counts disagreeing with Riot's totals. Tolerance: up to 1% of matches may be off, by at most 2 kills per team (see below) |
| accuracy | `counters_never_decrease` | ordering or parsing bugs in cumulative counters |
| validity | `valid_match_fields` | wrong queue, missing patch/start time, invalid winner |
| consistency | `wins_agree` | winner disagreeing between match, team and players |
| consistency | `surrender_labels_consistent` | contradictory surrender labels |

**Why kills have a tolerance:** Riot's team kill totals leave out deaths to neutral monsters.
The transform detects these from the killing source (the last entry of `victimDamageReceived`
is a monster). Before this rule, 82 of 6,000 matches (1.4%) were off; after it, about 30 (0.5%),
each by 1 kill (one by 2). The remaining cases are deaths where monster and champion damage are
mixed, and Riot's attribution can't be reproduced exactly from the timeline.

The report also summarises match counts by tier group and patch, remakes, and the date range
of the games.
