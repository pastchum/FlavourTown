"""Pure scoring functions, no database access.

Each item (a preparation) is a weighted set of compounds. A compound's weight in an item is:

- its odour activity, log(1 + OAV) with OAV = concentration / odour threshold, when the item
  reports a concentration in a known unit and the compound has a threshold;
- otherwise its IDF weight, so rare compounds count more than ubiquitous ones.

Two items score by weighted Jaccard (Ruzicka): sum of min weights / sum of max weights.
With no concentrations every weight is the IDF weight, and this reduces to the classic
IDF-weighted Jaccard: weight of shared compounds / weight of all compounds either item has.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

# Parts per billion per unit, for mass fractions. 1 mg/kg = 1 ppm = 1000 ppb.
# Per-volume units assume a water-like density, which holds for drinks and thresholds in water.
# "%" is left out: in volatile tables it's almost always relative peak area, not a mass fraction.
PPB_PER_UNIT = {
    "ppb": 1.0,
    "ug/kg": 1.0,
    "µg/kg": 1.0,
    "ng/g": 1.0,
    "ng/ml": 1.0,
    "ug/l": 1.0,
    "µg/l": 1.0,
    "ppm": 1_000.0,
    "mg/kg": 1_000.0,
    "ug/g": 1_000.0,
    "µg/g": 1_000.0,
    "ug/ml": 1_000.0,
    "µg/ml": 1_000.0,
    "mg/l": 1_000.0,
    "mg/100g": 10_000.0,
    "mg/100 g": 10_000.0,
    "mg/g": 1_000_000.0,
}

# item id -> {cid: odour activity value}; only the compounds whose OAV is known.
OdorActivity = dict[str, dict[int, float]]


def to_ppb(value: Optional[float], unit: Optional[str]) -> Optional[float]:
    """A concentration in ppb, or None when the value or unit is missing or unknown."""
    if value is None or unit is None:
        return None
    unit = unit.strip().lower().replace("μ", "µ")  # Greek mu to micro sign
    unit = re.sub(r"\s+(\w+)\s*[−-]\s*1$", r"/\1", unit)  # "µg g−1" to "µg/g"
    factor = PPB_PER_UNIT.get(unit)
    return None if factor is None else value * factor


def odor_activity(
    concentration: Optional[float], unit: Optional[str], threshold_ppb: Optional[float]
) -> Optional[float]:
    """Concentration over odour detection threshold, or None when either is unknown."""
    ppb = to_ppb(concentration, unit)
    if ppb is None or ppb < 0 or threshold_ppb is None or threshold_ppb <= 0:
        return None
    return ppb / threshold_ppb


def idf_weights(item_compounds: dict[str, set[int]]) -> dict[int, float]:
    """Rare compounds weigh more than ubiquitous ones."""
    n = len(item_compounds)
    counts: dict[int, int] = defaultdict(int)
    for compounds in item_compounds.values():
        for cid in compounds:
            counts[cid] += 1
    return {cid: math.log(1 + n / count) for cid, count in counts.items()}


def weighted_jaccard(a: set[int], b: set[int], weights: dict[int, float]) -> float:
    union = sum(weights[c] for c in a | b)
    if union == 0:
        return 0.0
    return sum(weights[c] for c in a & b) / union


def item_weights(
    compounds: set[int], idf: dict[int, float], oav: Optional[dict[int, float]] = None
) -> dict[int, float]:
    """One item's weight per compound: odour activity where known, IDF otherwise."""
    oav = oav or {}
    return {c: math.log1p(oav[c]) if c in oav else idf.get(c, 0.0) for c in compounds}


def ruzicka(a: dict[int, float], b: dict[int, float]) -> float:
    """Weighted Jaccard of two weight vectors: sum of minimums over sum of maximums."""
    union = sum(max(a.get(c, 0.0), b.get(c, 0.0)) for c in a.keys() | b.keys())
    if union == 0:
        return 0.0
    return sum(min(a[c], b[c]) for c in a.keys() & b.keys()) / union


@dataclass(frozen=True)
class Comparison:
    score: float
    shared: dict[int, float]  # shared cid -> its contribution, min of the two weights

    @property
    def shared_count(self) -> int:
        return len(self.shared)


def compare(a: dict[int, float], b: dict[int, float]) -> Comparison:
    """Score two weighted items and say which shared compounds carry the match."""
    return Comparison(
        score=ruzicka(a, b),
        shared={c: min(a[c], b[c]) for c in a.keys() & b.keys()},
    )


def top_k_similar(
    item_compounds: dict[str, set[int]],
    k: int,
    groups: Optional[dict[str, str]] = None,
    oav: Optional[OdorActivity] = None,
) -> list[tuple[str, str, float, int]]:
    """Return (source, target, score, shared_count) for each item's k best matches.

    Items in the same group (preparations of one ingredient) are never matched to each other.
    Candidates come from an inverted index on compounds, so only pairs sharing a compound are
    scored. Ties keep id order, so output is deterministic.
    """
    groups = groups or {}
    oav = oav or {}
    idf = idf_weights(item_compounds)
    weights = {i: item_weights(cids, idf, oav.get(i)) for i, cids in item_compounds.items()}

    holders: dict[int, list[str]] = defaultdict(list)
    for item in sorted(item_compounds):
        for cid in item_compounds[item]:
            holders[cid].append(item)

    edges = []
    for a in sorted(item_compounds):
        candidates = {b for cid in item_compounds[a] for b in holders[cid]}
        scored = []
        for b in sorted(candidates):
            if a == b or (a in groups and groups.get(b) == groups[a]):
                continue
            result = compare(weights[a], weights[b])
            if result.score > 0:
                scored.append((a, b, result.score, result.shared_count))
        scored.sort(key=lambda e: e[2], reverse=True)
        edges.extend(scored[:k])
    return edges
