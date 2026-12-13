"""Raw API responses on disk as gzipped JSON: data/raw/{matches,timelines}/<match_id>.json.gz."""

from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
from typing import Any

KINDS = ("matches", "timelines")


class RawStore:
    def __init__(self, data_dir: Path | str) -> None:
        self.root = Path(data_dir) / "raw"
        for kind in KINDS:
            (self.root / kind).mkdir(parents=True, exist_ok=True)

    def path(self, kind: str, match_id: str) -> Path:
        if kind not in KINDS:
            raise ValueError(kind)
        return self.root / kind / f"{match_id}.json.gz"

    def exists(self, kind: str, match_id: str) -> bool:
        return self.path(kind, match_id).exists()

    def save(self, kind: str, match_id: str, payload: Any) -> Path:
        """Write atomically (temp file + rename) so an interrupted run never leaves half a file."""
        final = self.path(kind, match_id)
        tmp = final.with_name(final.name + ".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            json.dump(payload, fh, separators=(",", ":"))
        os.replace(tmp, final)
        return final

    def load(self, kind: str, match_id: str) -> Any:
        with gzip.open(self.path(kind, match_id), "rt", encoding="utf-8") as fh:
            return json.load(fh)
