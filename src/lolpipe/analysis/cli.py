"""`lolpipe-analyze <analysis>`: run an analysis on data/processed and write results/."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from lolpipe.analysis import stomps
from lolpipe.config import load_settings


def run_stomps(processed: Path, out: Path, charts: bool = True) -> dict:
    fm = pd.read_parquet(processed / "fact_match.parquet")
    ftm = pd.read_parquet(processed / "fact_team_minute.parquet")
    leads = stomps.leads_at(fm, ftm)
    results = {
        "stomp_rates": stomps.stomp_rates(leads),
        "leader_win_curve": stomps.leader_win_curve(leads),
        "comeback_rates": stomps.comeback_rates(leads),
        "gold_scale": stomps.gold_scale(leads),
    }
    tests = pd.DataFrame([stomps.group_difference_test(leads, t) for t in stomps.THRESHOLDS])
    results["group_difference_tests"] = tests
    out.mkdir(parents=True, exist_ok=True)
    for name, df in results.items():
        df.round(4).to_csv(out / f"{name}.csv", index=False)
    if charts:
        from lolpipe.analysis import charts as ch

        ch.leader_win_chart(results["leader_win_curve"], out / "leader_win_curve.png")
        ch.stomp_rate_chart(results["stomp_rates"], out / "stomp_rates.png")
    (out / "summary.md").write_text(stomps.summary_markdown(leads, results))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lolpipe-analyze")
    parser.add_argument("analysis", choices=["stomps"])
    parser.add_argument("--processed", type=Path, default=None,
                        help="processed tables folder (default: DATA_DIR/processed)")
    parser.add_argument("--out", type=Path, default=Path("results/analysis1"))
    parser.add_argument("--no-charts", action="store_true")
    args = parser.parse_args(argv)
    processed = args.processed or load_settings(require_api_key=False).data_dir / "processed"
    if not (processed / "fact_match.parquet").exists():
        print(f"error: no tables in {processed}; run lolpipe-transform", file=sys.stderr)
        return 2
    run_stomps(processed, args.out, charts=not args.no_charts)
    print(f"wrote results to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
