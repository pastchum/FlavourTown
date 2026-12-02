import math

from flavour_graph.similarity.compare import compare_preparations
from flavour_graph.similarity.job import collect_inputs


def _compound(cid, idf, concentration=None, unit=None, threshold_ppb=None):
    return {
        "cid": cid,
        "name": f"c{cid}",
        "descriptors": [f"d{cid}"],
        "idf": idf,
        "concentration": concentration,
        "unit": unit,
        "threshold_ppb": threshold_ppb,
    }


def _prep(pid, ingredient, compounds):
    return {"id": pid, "name": pid, "ingredient_id": ingredient, "compounds": compounds}


def test_compare_preparations_scores_and_ranks_shared_compounds():
    a = _prep("onion:raw", "onion", [_compound(1, 0.5), _compound(2, 2.0), _compound(3, 1.0)])
    b = _prep("leek:raw", "leek", [_compound(1, 0.5), _compound(2, 2.0)])
    out = compare_preparations(a, b)
    assert math.isclose(out["score"], 2.5 / 3.5)
    assert out["shared_count"] == 2
    assert [c["cid"] for c in out["shared"]] == [2, 1]  # biggest contribution first
    assert out["shared"][0]["descriptors"] == ["d2"]
    assert out["same_ingredient"] is False


def test_compare_preparations_handles_missing_idf_and_no_compounds():
    a = _prep("onion:raw", "onion", [_compound(1, None)])
    b = _prep("onion:grilled", "onion", [])
    out = compare_preparations(a, b)
    assert out["score"] == 0.0 and out["shared"] == []
    assert out["same_ingredient"] is True


def test_collect_inputs_keeps_highest_odor_activity_per_compound():
    fetched = [
        {
            "id": "onion:raw",
            "ingredient_id": "onion",
            "contains": [
                {"cid": 1, "concentration": 1, "unit": "ppb", "threshold_ppb": 1},
                {"cid": 1, "concentration": 5, "unit": "ppb", "threshold_ppb": 1},
                {"cid": 2, "concentration": None, "unit": None, "threshold_ppb": 3},
            ],
        }
    ]
    compounds, groups, oav = collect_inputs(fetched)
    assert compounds == {"onion:raw": {1, 2}}
    assert groups == {"onion:raw": "onion"}
    assert oav == {"onion:raw": {1: 5.0}}
