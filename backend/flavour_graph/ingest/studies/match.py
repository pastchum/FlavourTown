"""Resolve extracted compounds to PubChem CIDs and add new rows to the reviewed CSV.

Rows already in data/studies/rows.csv are never changed, so review edits survive re-runs.
Reviewers set `status` to "reject" to drop a row, and fill in `cid` for unmatched ones.
"""

from __future__ import annotations

import csv
import json
import time
from typing import Optional
from urllib.parse import quote

import httpx

from . import pubchem_cache, reviewed_csv, rows_dir

PUBCHEM_URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{name}/cids/JSON"

FIELDS = [
    "status",
    "doi",
    "pmcid",
    "table",
    "model",
    "food",
    "preparation",
    "sample",
    "compound",
    "cas",
    "cid",
    "concentration",
    "unit",
    "odor_threshold",
    "threshold_unit",
    "threshold_medium",
    "oav",
    "source_cell",
]


def lookup(name: str) -> Optional[int]:
    """The CID for a compound name or CAS number, or None when PubChem knows neither."""
    response = httpx.get(PUBCHEM_URL.format(name=quote(name, safe="")), timeout=30)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return response.json()["IdentifierList"]["CID"][0]


class Resolver:
    """Looks up CAS number first, then name, caching every answer including misses."""

    def __init__(self) -> None:
        path = pubchem_cache()
        self.cache: dict[str, Optional[int]] = json.loads(path.read_text()) if path.exists() else {}

    def cid(self, row: dict) -> Optional[int]:
        for key in (row.get("cas"), row.get("compound")):
            if not key:
                continue
            if key not in self.cache:
                self.cache[key] = lookup(key)
                time.sleep(0.25)  # PubChem allows 5 requests a second
            if self.cache[key] is not None:
                return self.cache[key]
        return None

    def save(self) -> None:
        pubchem_cache().write_text(json.dumps(self.cache, indent=1, sort_keys=True))


def _key(row: dict) -> tuple:
    return (row["doi"], row["table"], row["sample"], row["compound"])


def read_reviewed() -> list[dict[str, str]]:
    if not reviewed_csv().exists():
        return []
    with open(reviewed_csv(), newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def match(resolver: Optional[Resolver] = None) -> None:
    resolver = resolver or Resolver()
    rows = read_reviewed()
    seen = {_key(r) for r in rows}
    added = unmatched = 0
    for path in sorted(rows_dir().glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if _key(row) in seen:
                continue
            seen.add(_key(row))
            cid = resolver.cid(row)
            rows.append({**row, "cid": cid or "", "status": "" if cid else "unmatched"})
            added += 1
            unmatched += cid is None
    resolver.save()
    reviewed_csv().parent.mkdir(parents=True, exist_ok=True)
    with open(reviewed_csv(), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{added} new rows, {unmatched} without a CID, in {reviewed_csv()}")
