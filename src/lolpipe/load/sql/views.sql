-- Analysis views. Recreated on every load.

-- Gold lead at 15:00 per game (analysis 1 in SQL)
CREATE OR REPLACE VIEW lol.v_leads_at_15 AS
SELECT m.match_id,
       m.platform,
       m.tier_group,
       m.patch,
       b.total_gold - r.total_gold                     AS gold_diff,
       abs(b.total_gold - r.total_gold)                AS abs_lead,
       (CASE WHEN b.total_gold >= r.total_gold THEN 100 ELSE 200 END) = m.winning_team_id
                                                       AS leader_won
FROM lol.fact_match m
JOIN lol.fact_team_minute b ON b.match_id = m.match_id AND b.team_id = 100 AND b.minute = 15
JOIN lol.fact_team_minute r ON r.match_id = m.match_id AND r.team_id = 200 AND r.minute = 15
WHERE NOT m.is_remake;

-- Share of one-sided games at 15:00 and how often the leader wins, per region and tier group
CREATE OR REPLACE VIEW lol.v_stomp_rates AS
SELECT l.platform,
       l.tier_group,
       t.tier_order,
       count(*)                                                    AS games,
       round(avg((l.abs_lead >= 3000)::int), 4)                    AS rate_3k,
       round(avg((l.abs_lead >= 5000)::int), 4)                    AS rate_5k,
       round(avg((l.abs_lead >= 8000)::int), 4)                    AS rate_8k,
       round(avg(l.leader_won::int) FILTER (WHERE l.abs_lead >= 5000), 4)
                                                                   AS leader_win_rate_5k
FROM lol.v_leads_at_15 l
JOIN lol.dim_tier_group t USING (tier_group)
GROUP BY l.platform, l.tier_group, t.tier_order;

-- Early-surrender rate per region and tier group (games that reached 15:00)
CREATE OR REPLACE VIEW lol.v_surrender_rates AS
SELECT m.platform,
       m.tier_group,
       count(*)                                           AS games,
       sum(m.ended_in_early_surrender::int)               AS early_surrenders,
       round(avg(m.ended_in_early_surrender::int), 4)     AS early_surrender_rate,
       round(avg(m.ended_in_surrender::int), 4)           AS surrender_rate
FROM lol.fact_match m
WHERE NOT m.is_remake AND NOT m.surrender_before_15 AND m.game_duration_s >= 900
GROUP BY m.platform, m.tier_group;
