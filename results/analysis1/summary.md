# Analysis 1: one-sided games at 15 minutes

Sample: 5,821 ranked solo games (NA, patches 26.23, 26.24; API game versions 16.23, 16.24) that reached 15:00, remakes excluded.
Lead = team gold difference at the 15:00 timeline frame. Intervals are 95% Wilson.

## Share of games with a lead of at least X at 15:00

| Tier group | Games | ≥ 3k | ≥ 5k | ≥ 8k |
|---|---|---|---|---|
| Iron–Emerald | 1,897 | 43.2% (41.0%–45.4%) | 18.8% (17.1%–20.6%) | 4.1% (3.3%–5.0%) |
| Diamond–Master | 1,950 | 40.7% (38.6%–42.9%) | 19.1% (17.4%–20.9%) | 4.8% (3.9%–5.8%) |
| GM–Challenger | 1,974 | 45.3% (43.1%–47.5%) | 21.6% (19.8%–23.4%) | 5.3% (4.4%–6.3%) |

Chi-square test of equal rates across the three groups:

- ≥ 3k: χ² = 8.37, df = 2, p = 0.015
- ≥ 5k: χ² = 5.72, df = 2, p = 0.057
- ≥ 8k: χ² = 3.18, df = 2, p = 0.204

## Win rate of the team ahead, by size of lead

| Lead at 15:00 | Iron–Emerald | Diamond–Master | GM–Challenger |
|---|---|---|---|
| 0–1k | 52.2% (n=395) | 55.5% (n=436) | 58.5% (n=441) |
| 1–2k | 64.6% (n=359) | 65.9% (n=405) | 65.8% (n=363) |
| 2–3k | 72.8% (n=324) | 74.9% (n=315) | 74.3% (n=276) |
| 3–4k | 78.7% (n=282) | 77.6% (n=237) | 81.9% (n=282) |
| 4–5k | 88.9% (n=180) | 85.4% (n=185) | 89.8% (n=186) |
| 5–6k | 88.4% (n=129) | 93.2% (n=133) | 94.4% (n=144) |
| 6–8k | 94.0% (n=151) | 93.8% (n=146) | 94.4% (n=178) |
| 8k+ | 98.7% (n=77) | 100.0% (n=93) | 96.2% (n=104) |

## Comebacks from 5k+ behind

| Tier group | Games behind 5k+ | Comebacks | Rate |
|---|---|---|---|
| Iron–Emerald | 357 | 25 | 7.0% (4.8%–10.1%) |
| Diamond–Master | 372 | 18 | 4.8% (3.1%–7.5%) |
| GM–Challenger | 426 | 22 | 5.2% (3.4%–7.7%) |
