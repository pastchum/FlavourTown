"""Reads data/sample/sample.json. A tiny hand-made dataset to exercise the pipeline end to end.

An ingredient lists its "preparations" ({"technique", "compounds"}), or just "compounds",
which is shorthand for a single raw preparation.

Real adapters (flavordb.py, foodb.py) follow the same shape: fetch raw files into
data/raw/<source>/, then parse them into a Dataset.
"""

from __future__ import annotations

import json

from ...config import settings
from ..models import (
    DEFAULT_TECHNIQUE,
    CompoundRecord,
    ContainsRecord,
    Dataset,
    IngredientRecord,
    PreparationRecord,
)

SOURCE = "sample"


def _preparations(raw_ingredient: dict) -> list[PreparationRecord]:
    raw_preps = raw_ingredient.get("preparations") or [
        {"technique": DEFAULT_TECHNIQUE, "compounds": raw_ingredient.get("compounds", [])}
    ]
    return [
        PreparationRecord(
            technique=p["technique"],
            name=p.get("name"),
            contains=[ContainsRecord(cid=cid, source=SOURCE) for cid in p["compounds"]],
        )
        for p in raw_preps
    ]


def load() -> Dataset:
    raw = json.loads((settings.data_dir / "sample" / "sample.json").read_text())
    compounds = [CompoundRecord(**c) for c in raw["compounds"]]
    ingredients = [
        IngredientRecord(
            id=i["id"],
            name=i["name"],
            category=i.get("category"),
            aliases=i.get("aliases", []),
            preparations=_preparations(i),
            sources=[SOURCE],
        )
        for i in raw["ingredients"]
    ]
    return Dataset(ingredients=ingredients, compounds=compounds)
