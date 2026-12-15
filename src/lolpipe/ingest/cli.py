"""Command-line entry point: `lolpipe-collect <command>`.

    lolpipe-collect run --target-per-group 300 --since 2026-12-01   # pilot, all steps
    lolpipe-collect status

Each command can be stopped and re-run; it continues from the saved state.
"""

from __future__ import annotations

import argparse
import logging
import math
import sys
from datetime import UTC, datetime

from lolpipe.config import TIER_GROUPS, add_server_argument, load_settings
from lolpipe.ingest.collector import discover_matches, download_matches, sample_players
from lolpipe.ingest.riot_client import RiotAuthError, RiotClient
from lolpipe.ingest.state import StateStore
from lolpipe.ingest.storage import RawStore

log = logging.getLogger("lolpipe")


def _date_to_epoch(value: str) -> int:
    return int(datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=UTC).timestamp())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lolpipe-collect", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    target = common.add_mutually_exclusive_group()
    target.add_argument("--target-per-group", type=int, default=300,
                        help="total matches to have per tier group (default 300 = pilot)")
    target.add_argument("--add-per-group", type=int, default=None,
                        help="collect this many NEW matches per tier group on top of what is "
                             "already downloaded (for scheduled runs)")
    common.add_argument("--groups", nargs="+", choices=list(TIER_GROUPS),
                        default=list(TIER_GROUPS), help="tier groups to work on")
    add_server_argument(common)

    for name, help_text in [
        ("run", "sample + discover + download"),
        ("sample", "sample players per tier"),
        ("discover", "fetch match IDs from sampled players"),
        ("download", "download match + timeline JSON"),
    ]:
        p = sub.add_parser(name, parents=[common], help=help_text)
        p.add_argument("--players-per-group", type=int, default=None,
                       help="players to sample per group (default: target / 8, at least 24)")
        p.add_argument("--matches-per-player", type=int, default=20)
        p.add_argument("--since", type=_date_to_epoch, default=None, metavar="YYYY-MM-DD",
                       help="only matches that started on/after this date (UTC)")
        p.add_argument("--seed", type=int, default=42)

    status = sub.add_parser("status", help="show progress per tier group")
    add_server_argument(status)
    return parser


def _setup_logging(data_dir, verbose: bool) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    logfile = logging.FileHandler(data_dir / "collector.log", encoding="utf-8")
    logfile.setFormatter(fmt)
    log.handlers[:] = [console, logfile]
    log.setLevel(logging.DEBUG if verbose else logging.INFO)


def print_status(state: StateStore) -> None:
    rows = state.summary()
    if not rows:
        print("No matches discovered yet.")
        return
    print(f"{'group':<16}{'done':>8}{'pending':>9}{'missing':>9}{'dup seen':>10}")
    for r in rows:
        print(f"{r['tier_group']:<16}{r['done'] or 0:>8}{r['pending'] or 0:>9}"
              f"{r['missing'] or 0:>9}{r['duplicates_seen'] or 0:>10}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = load_settings(require_api_key=args.command != "status", server=args.server)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    _setup_logging(settings.data_dir, args.verbose)
    state = StateStore(settings.data_dir / "collector.sqlite")
    try:
        if args.command == "status":
            print_status(state)
            return 0

        groups = tuple(args.groups)
        if args.add_per_group is not None:
            target = {g: state.match_count(g, ("done",)) + args.add_per_group for g in groups}
            log.info("targets this run: %s", target)
        else:
            target = {g: args.target_per_group for g in groups}
        players = args.players_per_group or max(24, math.ceil(max(target.values()) / 8))
        client = RiotClient(settings.riot_api_key, settings.platform, settings.region)
        raw = RawStore(settings.data_dir)

        if args.command in ("run", "sample"):
            sample_players(client, state, players, seed=args.seed, groups=groups)
        if args.command in ("run", "discover"):
            discover_matches(client, state, target, args.matches_per_player,
                             start_time=args.since, groups=groups)
        if args.command in ("run", "download"):
            download_matches(client, state, raw, target, groups=groups)
        print_status(state)
        return 0
    except RiotAuthError as exc:
        log.error("%s", exc)
        return 2
    except KeyboardInterrupt:
        log.info("Stopped. Run the same command again to continue.")
        return 130
    finally:
        state.close()


if __name__ == "__main__":
    sys.exit(main())
