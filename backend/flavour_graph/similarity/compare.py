"""Score any two preparations on demand, with the same weights the similarity job uses.

SIMILAR_TO only holds each preparation's top k matches; this answers "how alike are A and B?"
for any pair, and ranks the shared compounds by how much each contributes to the score.
"""

from __future__ import annotations

from typing import Any

from .scoring import compare, item_weights, odor_activity


def _weights(prep: dict[str, Any]) -> dict[int, float]:
    idf: dict[int, float] = {}
    oav: dict[int, float] = {}
    for c in prep["compounds"]:
        idf[c["cid"]] = c["idf"] or 0.0  # stored by the similarity job; None until it runs
        value = odor_activity(c["concentration"], c["unit"], c["threshold_ppb"])
        if value is not None:
            oav[c["cid"]] = max(value, oav.get(c["cid"], 0.0))
    return item_weights(set(idf), idf, oav)


def compare_preparations(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """a and b are rows of queries.COMPARE: one preparation each, with its compounds."""
    result = compare(_weights(a), _weights(b))
    compound = {c["cid"]: c for c in a["compounds"]}
    shared = sorted(result.shared.items(), key=lambda item: (-item[1], item[0]))
    return {
        "a": {"id": a["id"], "name": a["name"], "ingredient_id": a["ingredient_id"]},
        "b": {"id": b["id"], "name": b["name"], "ingredient_id": b["ingredient_id"]},
        "same_ingredient": a["ingredient_id"] == b["ingredient_id"],
        "score": result.score,
        "shared_count": result.shared_count,
        "shared": [
            {
                "cid": cid,
                "name": compound[cid]["name"],
                "descriptors": compound[cid]["descriptors"],
                "weight": weight,
            }
            for cid, weight in shared
        ],
    }
