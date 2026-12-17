"""`lolpipe-analyze <analysis>`: run an analysis on data/processed and write results/."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from lolpipe.analysis import regions, stomps, surrender
from lolpipe.config import SERVERS, add_server_argument, load_settings, server_results_dir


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
    (out / "summary.md").write_text(stomps.summary_markdown(leads, results), encoding="utf-8")
    return results


def run_surrender(processed: Path, out: Path, charts: bool = True) -> dict:
    fm = pd.read_parquet(processed / "fact_match.parquet")
    ftm = pd.read_parquet(processed / "fact_team_minute.parquet")
    snap = surrender.behind_team_snapshots(fm, ftm)
    curve = surrender.surrender_curve(snap)
    models = surrender.fit_models(snap)
    out.mkdir(parents=True, exist_ok=True)
    curve.round(4).to_csv(out / "surrender_curve.csv", index=False)
    for name in ("model_gold_tier", "model_full"):
        if name in models:
            models[name].round(4).to_csv(out / f"{name}.csv", index=False)
        else:  # don't leave a model from an earlier, larger run next to these results
            (out / f"{name}.csv").unlink(missing_ok=True)
    if charts:
        from lolpipe.analysis import charts as ch

        ch.surrender_curve_chart(curve, out / "surrender_curve.png")
        if "model_full" in models:
            ch.odds_ratio_chart(models["model_full"], surrender.FEATURES, out / "odds_ratios.png")
        else:
            (out / "odds_ratios.png").unlink(missing_ok=True)
    (out / "summary.md").write_text(surrender.summary_markdown(snap, curve, models),
                                    encoding="utf-8")
    return {"curve": curve, **models}


def run_regions(servers: list[str], out: Path, charts: bool = True) -> dict:
    per_server = {}
    for server in servers:
        processed = load_settings(require_api_key=False, server=server).data_dir / "processed"
        if not (processed / "fact_match.parquet").exists():
            raise FileNotFoundError(f"no tables for {server} in {processed}; run "
                                    f"lolpipe-transform --server {server}")
        per_server[server] = regions.load_server(processed)
    results = regions.compare(per_server)
    out.mkdir(parents=True, exist_ok=True)
    for name, df in results.items():
        df.round(4).to_csv(out / f"{name}.csv", index=False)
    if charts:
        from lolpipe.analysis import charts as ch

        ch.region_rates_chart(results["stomp_rates"], servers,
                              "One-sided games at 15:00, by server",
                              "Share of games with a 5k+ gold lead at 15:00, 95% intervals.",
                              "Share of games (%)", out / "stomp_rates.png")
        ch.region_rates_chart(results["surrender_rates"], servers,
                              "Early surrenders, by server",
                              "Team behind at 14:00 surrendering at 15:00–20:00, "
                              "95% intervals.", "Surrendered early (%)",
                              out / "surrender_rates.png")
        ch.region_odds_chart(results["tier_odds_ratios"], servers, out / "tier_odds_ratios.png")
    (out / "summary.md").write_text(regions.summary_markdown(results, servers),
                                    encoding="utf-8")
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lolpipe-analyze")
    parser.add_argument("analysis", choices=["stomps", "surrender", "regions"])
    parser.add_argument("--processed", type=Path, default=None,
                        help="processed tables folder (default: DATA_DIR/processed)")
    parser.add_argument("--out", type=Path, default=None,
                        help="default: results/analysis1, results/analysis2 or results/regions "
                             "(results/<server>/... for non-NA servers)")
    parser.add_argument("--servers", nargs="+", choices=sorted(SERVERS),
                        default=["na", "kr", "euw"], help="servers to compare (regions only)")
    parser.add_argument("--no-charts", action="store_true")
    add_server_argument(parser)
    args = parser.parse_args(argv)

    if args.analysis == "regions":
        out = args.out or Path("results/regions")
        try:
            run_regions(args.servers, out, charts=not args.no_charts)
        except FileNotFoundError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(f"wrote results to {out}")
        return 0

    settings = load_settings(require_api_key=False, server=args.server)
    processed = args.processed or settings.data_dir / "processed"
    if not (processed / "fact_match.parquet").exists():
        print(f"error: no tables in {processed}; run lolpipe-transform", file=sys.stderr)
        return 2
    base = server_results_dir(args.server)
    if args.analysis == "stomps":
        out = args.out or base / "analysis1"
        run_stomps(processed, out, charts=not args.no_charts)
    else:
        out = args.out or base / "analysis2"
        run_surrender(processed, out, charts=not args.no_charts)
    print(f"wrote results to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
