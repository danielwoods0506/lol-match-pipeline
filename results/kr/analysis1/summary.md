# Analysis 1: one-sided games at 15 minutes

Sample: 5,819 ranked solo games (NA, patches 26.23, 26.24; API game versions 16.23, 16.24) that reached 15:00, remakes excluded.
Lead = team gold difference at the 15:00 timeline frame. Intervals are 95% Wilson.

## Share of games with a lead of at least X at 15:00

| Tier group | Games | ≥ 3k | ≥ 5k | ≥ 8k |
|---|---|---|---|---|
| Iron–Emerald | 1,897 | 47.7% (45.5%–50.0%) | 23.8% (21.9%–25.7%) | 6.9% (5.8%–8.1%) |
| Diamond–Master | 1,946 | 44.7% (42.5%–46.9%) | 22.3% (20.5%–24.2%) | 5.9% (4.9%–7.0%) |
| GM–Challenger | 1,976 | 47.8% (45.6%–50.0%) | 25.9% (24.0%–27.9%) | 8.6% (7.4%–9.9%) |

Chi-square test of equal rates across the three groups:

- ≥ 3k: χ² = 4.79, df = 2, p = 0.091
- ≥ 5k: χ² = 7.28, df = 2, p = 0.026
- ≥ 8k: χ² = 10.66, df = 2, p = 0.005

## Win rate of the team ahead, by size of lead

| Lead at 15:00 | Iron–Emerald | Diamond–Master | GM–Challenger |
|---|---|---|---|
| 0–1k | 53.4% (n=365) | 57.0% (n=416) | 51.9% (n=376) |
| 1–2k | 63.5% (n=353) | 69.3% (n=345) | 70.6% (n=337) |
| 2–3k | 75.9% (n=274) | 76.2% (n=315) | 75.2% (n=319) |
| 3–4k | 81.7% (n=262) | 84.6% (n=253) | 79.3% (n=246) |
| 4–5k | 89.1% (n=192) | 82.6% (n=184) | 89.2% (n=186) |
| 5–6k | 89.4% (n=123) | 89.4% (n=142) | 90.7% (n=161) |
| 6–8k | 94.4% (n=198) | 93.8% (n=176) | 96.7% (n=182) |
| 8k+ | 98.5% (n=130) | 99.1% (n=115) | 98.2% (n=169) |

## Comebacks from 5k+ behind

| Tier group | Games behind 5k+ | Comebacks | Rate |
|---|---|---|---|
| Iron–Emerald | 451 | 26 | 5.8% (4.0%–8.3%) |
| Diamond–Master | 433 | 27 | 6.2% (4.3%–8.9%) |
| GM–Challenger | 512 | 24 | 4.7% (3.2%–6.9%) |
