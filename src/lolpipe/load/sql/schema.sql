-- Warehouse schema for lol-match-pipeline. Safe to run repeatedly.
CREATE SCHEMA IF NOT EXISTS lol;

CREATE TABLE IF NOT EXISTS lol.dim_tier_group (
    tier_group  text PRIMARY KEY,
    label       text NOT NULL,
    tier_order  smallint NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS lol.dim_patch (
    patch          text PRIMARY KEY,
    first_game_at  timestamptz NOT NULL,
    last_game_at   timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS lol.fact_match (
    match_id                   text PRIMARY KEY,
    platform                   text NOT NULL,
    tier_group                 text NOT NULL REFERENCES lol.dim_tier_group,
    seed_tier                  text,
    queue_id                   integer NOT NULL,
    game_version               text,
    patch                      text NOT NULL REFERENCES lol.dim_patch,
    game_start                 timestamptz NOT NULL,
    game_duration_s            integer NOT NULL CHECK (game_duration_s > 0),
    winning_team_id            smallint CHECK (winning_team_id IN (100, 200)),
    is_remake                  boolean NOT NULL,
    ended_in_surrender         boolean NOT NULL,
    ended_in_early_surrender   boolean NOT NULL,
    surrender_before_15        boolean NOT NULL,
    surrendering_team_id       smallint CHECK (surrendering_team_id IN (100, 200)),
    riot_early_surrender_flag  boolean NOT NULL,
    ended_by_behavior_vote     boolean NOT NULL DEFAULT false,
    loaded_at                  timestamptz NOT NULL DEFAULT now()
);
-- for warehouses created before this column existed
ALTER TABLE lol.fact_match
    ADD COLUMN IF NOT EXISTS ended_by_behavior_vote boolean NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS fact_match_group_patch ON lol.fact_match (platform, tier_group, patch);

CREATE TABLE IF NOT EXISTS lol.fact_team (
    match_id              text NOT NULL REFERENCES lol.fact_match ON DELETE CASCADE,
    team_id               smallint NOT NULL CHECK (team_id IN (100, 200)),
    win                   boolean NOT NULL,
    kills                 integer,
    towers_destroyed      integer,
    inhibitors_destroyed  integer,
    dragons               integer,
    heralds               integer,
    grubs                 integer,
    barons                integer,
    first_blood           boolean,
    first_tower           boolean,
    PRIMARY KEY (match_id, team_id)
);

CREATE TABLE IF NOT EXISTS lol.fact_participant (
    match_id               text NOT NULL,
    participant_id         smallint NOT NULL,
    team_id                smallint NOT NULL,
    puuid                  text,
    champion_name          text,
    team_position          text,
    win                    boolean NOT NULL,
    kills                  integer,
    deaths                 integer,
    assists                integer,
    gold_earned            integer,
    minions_killed         integer,
    jungle_minions_killed  integer,
    vision_score           integer,
    champ_level            smallint,
    damage_to_champions    integer,
    PRIMARY KEY (match_id, participant_id),
    FOREIGN KEY (match_id, team_id) REFERENCES lol.fact_team ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS fact_participant_champion ON lol.fact_participant (champion_name);

CREATE TABLE IF NOT EXISTS lol.fact_team_minute (
    match_id              text NOT NULL,
    team_id               smallint NOT NULL,
    frame_index           smallint NOT NULL,
    minute                smallint,          -- null on the end-of-game frame
    is_final_frame        boolean NOT NULL,
    timestamp_ms          integer NOT NULL,
    total_gold            integer NOT NULL,
    total_xp              integer NOT NULL,
    cs                    integer NOT NULL,
    kills                 integer NOT NULL,
    deaths                integer NOT NULL,
    max_player_deaths     integer NOT NULL,
    towers_destroyed      integer NOT NULL,
    inhibitors_destroyed  integer NOT NULL,
    plates_destroyed      integer NOT NULL,
    dragons               integer NOT NULL,
    heralds               integer NOT NULL,
    grubs                 integer NOT NULL,
    barons                integer NOT NULL,
    PRIMARY KEY (match_id, team_id, frame_index),
    FOREIGN KEY (match_id, team_id) REFERENCES lol.fact_team ON DELETE CASCADE,
    CHECK (is_final_frame = (minute IS NULL))
);
-- "the state at minute N" is one row per team; also the main access path for analyses
CREATE UNIQUE INDEX IF NOT EXISTS fact_team_minute_by_minute
    ON lol.fact_team_minute (minute, match_id, team_id) WHERE minute IS NOT NULL;

CREATE TABLE IF NOT EXISTS lol.load_run (
    run_id      bigserial PRIMARY KEY,
    started_at  timestamptz NOT NULL DEFAULT now(),
    source      text NOT NULL,
    row_counts  jsonb NOT NULL
);
