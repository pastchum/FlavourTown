"""Sensomics studies: reads data/studies/rows.csv, written by ingest.studies and reviewed by hand.

Rows marked "reject", and rows without a PubChem CID, are skipped. Every paper a loaded row comes
from must be credited in data/studies/credits.csv, or loading fails. Each CONTAINS edge's source
is the study's DOI, or its PMCID when it has none. When a study reports several samples of one preparation, the edge carries
their median concentration in ppb. A compound's odour threshold is the median of the water
thresholds the studies report; thresholds in air or oil aren't comparable, so they're ignored.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from statistics import median
from typing import Optional

from ...similarity.scoring import to_ppb
from ..models import (
    DEFAULT_TECHNIQUE,
    CompoundRecord,
    ContainsRecord,
    Dataset,
    IngredientRecord,
    PreparationRecord,
)
from ..normalize import Aliases, normalize_technique, slugify
from ..studies import reviewed_csv
from ..studies.credits import credited


def _float(cell: str) -> Optional[float]:
    return float(cell) if cell.strip() else None


def _source(row: dict[str, str]) -> str:
    return f"doi:{row['doi']}" if row["doi"] else f"pmcid:{row['pmcid']}"


def is_study_source(source: str) -> bool:
    return source.startswith(("doi:", "pmcid:"))


def named_only_by_studies(dataset: Dataset, aliases: Aliases) -> list[IngredientRecord]:
    """Ingredients no curated source or alias vouches for: likely new foods, or missed aliases."""
    targets = {a.ingredient_id for a in aliases.values()}
    return [
        i
        for i in dataset.ingredients
        if i.id not in targets and all(is_study_source(s) for s in i.sources or [""])
    ]


def load() -> Dataset:
    path = reviewed_csv()
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found; build it with python -m flavour_graph.ingest.studies"
        )
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["cid"].strip() and r["status"] != "reject"]
    uncredited = sorted({r["pmcid"] for r in rows} - credited())
    if uncredited:
        raise ValueError(
            f"Rows derive from uncredited papers {uncredited}; "
            "credit them with python -m flavour_graph.ingest.studies extract"
        )

    food_names: dict[str, str] = {}
    compound_names: dict[int, str] = {}
    concentrations: dict[tuple[str, str, int, str], list[float]] = defaultdict(list)
    thresholds: dict[int, list[float]] = defaultdict(list)
    for r in rows:
        cid = int(r["cid"])
        food = r["food"].strip().lower()
        food_names.setdefault(slugify(food), food[:1].upper() + food[1:])
        compound_names.setdefault(cid, r["compound"])
        technique = normalize_technique(r["preparation"] or DEFAULT_TECHNIQUE)
        values = concentrations[(slugify(food), technique, cid, _source(r))]
        ppb = to_ppb(_float(r["concentration"]), r["unit"])
        if ppb is not None:
            values.append(ppb)
        if r["threshold_medium"] == "water":
            threshold = to_ppb(_float(r["odor_threshold"]), r["threshold_unit"])
            if threshold:
                thresholds[cid].append(threshold)

    # One record per food per study, so an alias scoped to a study corrects only that study.
    preparations: dict[tuple[str, str], dict[str, PreparationRecord]] = defaultdict(dict)
    for (food_id, technique, cid, source), values in concentrations.items():
        prep = preparations[(food_id, source)].setdefault(
            technique, PreparationRecord(technique=technique)
        )
        prep.contains.append(
            ContainsRecord(
                cid=cid,
                source=source,
                concentration=median(values) if values else None,
                unit="ppb" if values else None,
            )
        )
    return Dataset(
        ingredients=[
            IngredientRecord(
                id=food_id,
                name=food_names[food_id],
                preparations=list(preps.values()),
                sources=[source],
            )
            for (food_id, source), preps in preparations.items()
        ],
        compounds=[
            CompoundRecord(
                cid=cid,
                name=name,
                odor_threshold_ppb=median(thresholds[cid]) if thresholds[cid] else None,
            )
            for cid, name in compound_names.items()
        ],
    )
