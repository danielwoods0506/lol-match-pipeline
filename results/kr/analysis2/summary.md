# Analysis 2: what goes with an early surrender?

Unit: the team behind in gold at 14:00, one per game (5,819 games that reached 15:00; remakes and pre-15:00 surrenders excluded). Outcome: that team surrendered between 15:00 and 20:00. All features are measured at 14:00.

## Early-surrender rate by tier group

| Tier group | Teams behind | Early surrenders | Rate |
|---|---|---|---|
| Iron–Emerald | 1,897 | 215 | 11.3% (10.0%–12.8%) |
| Diamond–Master | 1,946 | 247 | 12.7% (11.3%–14.2%) |
| GM–Challenger | 1,976 | 425 | 21.5% (19.8%–23.4%) |

## Early-surrender rate by gold deficit at 14:00

| Deficit | Iron–Emerald | Diamond–Master | GM–Challenger |
|---|---|---|---|
| 0–1k | 0.7% (3/415) | 1.5% (7/466) | 4.0% (18/450) |
| 1–2k | 3.7% (14/375) | 3.7% (14/378) | 5.9% (21/356) |
| 2–3k | 3.6% (11/303) | 6.3% (20/317) | 15.2% (50/328) |
| 3–4k | 6.6% (16/241) | 12.8% (34/265) | 19.7% (47/239) |
| 4–5k | 15.3% (29/190) | 17.1% (30/175) | 32.5% (64/197) |
| 5–6k | 25.5% (36/141) | 25.4% (34/134) | 40.4% (63/156) |
| 6–8k | 39.2% (60/153) | 45.9% (68/148) | 56.2% (90/160) |
| 8k+ | 58.2% (46/79) | 63.5% (40/63) | 80.0% (72/90) |

## Model 1: gold deficit + tier group (logistic regression, odds ratios)

| Term | Odds ratio | 95% interval | z |
|---|---|---|---|
| Gold deficit (per 1k) | 1.70 | 1.64–1.76 | 29.0 |
| Diamond–Master (vs Iron–Emerald) | 1.33 | 1.06–1.66 | 2.5 |
| GM–Challenger (vs Iron–Emerald) | 2.64 | 2.14–3.24 | 9.2 |

## Model 2: all features (logistic regression, odds ratios)

| Term | Odds ratio | 95% interval | z |
|---|---|---|---|
| Gold deficit (per 1k) | 1.43 | 1.31–1.56 | 8.0 |
| Deficit grew since 10:00 (per 1k) | 1.21 | 1.12–1.30 | 4.8 |
| Kill deficit (per kill) | 1.08 | 1.04–1.12 | 4.3 |
| Tower deficit (per tower) | 0.80 | 0.71–0.91 | -3.5 |
| Dragon deficit (per dragon) | 1.06 | 0.98–1.14 | 1.5 |
| Void grub deficit (per grub) | 1.01 | 0.98–1.05 | 0.8 |
| Most deaths by one player (per death) | 1.00 | 0.93–1.07 | 0.0 |
| Diamond–Master (vs Iron–Emerald) | 1.30 | 1.04–1.63 | 2.3 |
| GM–Challenger (vs Iron–Emerald) | 2.63 | 2.13–3.23 | 9.1 |
