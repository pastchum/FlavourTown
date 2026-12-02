"""FlavorDB adapter.

The FlavorDB site (cosylab.iiitd.edu.in) is offline, so the raw data is a scraped CSV
snapshot on GitHub, pinned to one commit and checked against known hashes.

1. fetch(): download the snapshot into data/raw/flavordb/ (skip files that already exist).
2. load(): parse the raw files into a Dataset, keyed on PubChem CID.

FlavorDB lists which compounds an entity carries, without concentrations or cooking
technique, so every entity loads as one raw preparation.
"""

from __future__ import annotations

import ast
import csv
import hashlib
from pathlib import Path

import httpx

from ...config import settings
from ..models import (
    DEFAULT_TECHNIQUE,
    CompoundRecord,
    ContainsRecord,
    Dataset,
    IngredientRecord,
    PreparationRecord,
)
from ..normalize import slugify

SOURCE = "flavordb"

SNAPSHOT_URL = (
    "https://raw.githubusercontent.com/tarek-kerbedj/flavor_db2.0/"
    "3ba02ba8b76ab476d5f51582687d495a8b8434d7"
)
FILES = {
    "flavor_db.csv": "811b62d6a01294907e4d5306168749cd70056e43002ff20421890f80dc534ece",
    "molecules.csv": "bd2c0956382f9ea4642808e6d48d887923c471e3bef45114563d0dca95f4397e",
}


def raw_dir() -> Path:
    return settings.data_dir / "raw" / SOURCE


def fetch() -> None:
    raw_dir().mkdir(parents=True, exist_ok=True)
    for name, sha256 in FILES.items():
        path = raw_dir() / name
        if path.exists():
            print(f"{name}: already present")
            continue
        response = httpx.get(f"{SNAPSHOT_URL}/{name}", timeout=60, follow_redirects=True)
        response.raise_for_status()
        digest = hashlib.sha256(response.content).hexdigest()
        if digest != sha256:
            raise RuntimeError(f"{name}: expected sha256 {sha256}, got {digest}")
        path.write_bytes(response.content)
        print(f"{name}: downloaded {len(response.content)} bytes")


def _set_cell(cell: str) -> set:
    """Cells hold Python set literals, e.g. "{'sweet', 'fruity'}" or "{1031, 527}".

    A few are blank, and three flavour profiles are a bare word ("odorless").
    """
    cell = cell.strip()
    if not cell:
        return set()
    if not cell.startswith("{"):
        return {cell}
    return ast.literal_eval(cell)


def _rows(name: str) -> list[dict[str, str]]:
    with open(raw_dir() / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _compound(row: dict[str, str]) -> CompoundRecord:
    return CompoundRecord(
        cid=int(row["pubchem id"]),
        name=row["common name"].strip(),
        descriptors=sorted(_set_cell(row["flavor profile"])),
    )


def _ingredient(row: dict[str, str]) -> IngredientRecord:
    name = row["alias"].strip()
    synonyms = {s.strip().lower() for s in _set_cell(row["synonyms"])}
    return IngredientRecord(
        id=slugify(name),
        name=name[:1].upper() + name[1:],
        category=row["category"].strip() or None,
        aliases=sorted(synonyms - {"", name.lower()}),
        sources=[SOURCE],
        preparations=[
            PreparationRecord(
                technique=DEFAULT_TECHNIQUE,
                contains=[
                    ContainsRecord(cid=cid, source=SOURCE)
                    for cid in sorted(_set_cell(row["molecules"]))
                ],
            )
        ],
    )


def load() -> Dataset:
    fetch()
    return Dataset(
        ingredients=[_ingredient(row) for row in _rows("flavor_db.csv")],
        compounds=[_compound(row) for row in _rows("molecules.csv")],
    )


def main() -> None:
    fetch()


if __name__ == "__main__":
    main()
