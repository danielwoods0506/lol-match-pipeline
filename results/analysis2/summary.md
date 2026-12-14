# Analysis 2: what goes with an early surrender?

Unit: the team behind in gold at 14:00, one per game (5,822 games that reached 15:00; remakes and pre-15:00 surrenders excluded). Outcome: that team surrendered between 15:00 and 20:00. All features are measured at 14:00.

## Early-surrender rate by tier group

| Tier group | Teams behind | Early surrenders | Rate |
|---|---|---|---|
| Iron–Emerald | 1,897 | 119 | 6.3% (5.3%–7.5%) |
| Diamond–Master | 1,951 | 140 | 7.2% (6.1%–8.4%) |
| GM–Challenger | 1,974 | 207 | 10.5% (9.2%–11.9%) |

## Early-surrender rate by gold deficit at 14:00

| Deficit | Iron–Emerald | Diamond–Master | GM–Challenger |
|---|---|---|---|
| 0–1k | 1.5% (7/455) | 1.1% (5/466) | 2.1% (10/472) |
| 1–2k | 1.2% (5/421) | 2.3% (10/434) | 3.3% (13/399) |
| 2–3k | 3.2% (10/316) | 5.7% (20/349) | 5.8% (20/342) |
| 3–4k | 5.9% (15/254) | 5.4% (14/257) | 13.3% (36/271) |
| 4–5k | 7.1% (13/182) | 10.0% (17/170) | 14.0% (25/179) |
| 5–6k | 19.0% (22/116) | 16.5% (18/109) | 31.3% (36/115) |
| 6–8k | 24.1% (27/112) | 30.6% (37/121) | 24.1% (32/133) |
| 8k+ | 48.8% (20/41) | 42.2% (19/45) | 55.6% (35/63) |

## Model 1: gold deficit + tier group (logistic regression, odds ratios)

| Term | Odds ratio | 95% interval | z |
|---|---|---|---|
| Gold deficit (per 1k) | 1.60 | 1.54–1.67 | 22.2 |
| Diamond–Master (vs Iron–Emerald) | 1.17 | 0.89–1.53 | 1.1 |
| GM–Challenger (vs Iron–Emerald) | 1.71 | 1.33–2.20 | 4.1 |

## Model 2: all features (logistic regression, odds ratios)

| Term | Odds ratio | 95% interval | z |
|---|---|---|---|
| Gold deficit (per 1k) | 1.16 | 1.04–1.29 | 2.7 |
| Deficit grew since 10:00 (per 1k) | 1.30 | 1.18–1.43 | 5.2 |
| Kill deficit (per kill) | 1.16 | 1.11–1.22 | 6.5 |
| Tower deficit (per tower) | 0.88 | 0.75–1.02 | -1.7 |
| Dragon deficit (per dragon) | 1.12 | 1.03–1.23 | 2.5 |
| Void grub deficit (per grub) | 1.01 | 0.97–1.05 | 0.3 |
| Most deaths by one player (per death) | 0.93 | 0.85–1.02 | -1.6 |
| Diamond–Master (vs Iron–Emerald) | 1.15 | 0.87–1.51 | 1.0 |
| GM–Challenger (vs Iron–Emerald) | 1.72 | 1.33–2.23 | 4.2 |
