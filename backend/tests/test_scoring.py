import math

from flavour_graph.similarity.scoring import (
    compare,
    idf_weights,
    item_weights,
    odor_activity,
    top_k_similar,
    weighted_jaccard,
)


def test_rare_shared_compound_outweighs_common_one():
    data = {
        "a": {1, 2},
        "b": {1, 2},  # shares rare compound 2 with a
        "c": {1, 3},  # shares only ubiquitous compound 1 with a
        "d": {1, 4},
    }
    weights = idf_weights(data)
    assert weights[2] > weights[1]
    assert weighted_jaccard(data["a"], data["b"], weights) > weighted_jaccard(
        data["a"], data["c"], weights
    )


def test_top_k_limits_and_orders():
    data = {"a": {1, 2}, "b": {1, 2}, "c": {1, 3}, "d": {9}}
    edges = top_k_similar(data, k=1)
    assert ("a", "b", 1.0, 2) in edges
    assert all(e[0] != "d" for e in edges)  # no shared compounds, no edges
    assert len([e for e in edges if e[0] == "a"]) == 1


def test_preparations_of_one_ingredient_are_not_matched():
    data = {"onion:raw": {1, 2}, "onion:grilled": {1, 2}, "garlic:raw": {1, 3}}
    groups = {"onion:raw": "onion", "onion:grilled": "onion", "garlic:raw": "garlic"}
    edges = top_k_similar(data, k=5, groups=groups)
    assert {(a, b) for a, b, *_ in edges} == {
        ("onion:raw", "garlic:raw"),
        ("onion:grilled", "garlic:raw"),
        ("garlic:raw", "onion:grilled"),
        ("garlic:raw", "onion:raw"),
    }


def test_without_concentrations_matches_idf_weighted_jaccard():
    data = {"a": {1, 2, 3}, "b": {2, 3, 4}, "c": {1, 4}, "d": {3}}
    weights = idf_weights(data)
    for a, b, score, shared in top_k_similar(data, k=10):
        assert math.isclose(score, weighted_jaccard(data[a], data[b], weights))
        assert shared == len(data[a] & data[b])


def test_inverted_index_matches_brute_force():
    data = {f"i{n}": {(n * 7 + j) % 13 for j in range(n % 4 + 1)} for n in range(30)}
    weights = idf_weights(data)
    brute = []
    for a in sorted(data):
        scored = [
            (a, b, weighted_jaccard(data[a], data[b], weights), len(data[a] & data[b]))
            for b in sorted(data)
            if a != b and data[a] & data[b]
        ]
        scored.sort(key=lambda e: e[2], reverse=True)
        brute.extend(scored[:3])
    assert top_k_similar(data, k=3) == brute


def test_odor_activity_converts_units_and_rejects_unknowns():
    assert odor_activity(1, "mg/kg", 10) == 100  # 1000 ppb over a 10 ppb threshold
    assert odor_activity(2, "mg/100g", 20_000) == 1
    assert odor_activity(5, "µg/kg", 1) == odor_activity(5, "ug/kg", 1) == 5
    assert odor_activity(1, "furlongs", 10) is None
    assert odor_activity(2, "μg/mL", 1_000) == 2  # Greek mu; 2 µg/mL is 2000 ppb in water
    assert odor_activity(1, "mg/g", 1_000) == 1_000  # 1 mg/g is 1,000,000 ppb
    assert odor_activity(3, "µg g−1", 1_000) == odor_activity(3, "mg kg-1", 1_000) == 3
    assert odor_activity(5, "%", 10) is None  # relative peak area, not a mass fraction
    assert odor_activity(46, "FD factor", 10) is None
    assert odor_activity(None, "ppb", 10) is None
    assert odor_activity(1, "ppb", None) is None
    assert odor_activity(1, "ppb", 0) is None


def test_potent_shared_compound_drives_the_match():
    # a and b share compound 1 far above its threshold; a and c share compound 2 barely.
    data = {"a": {1, 2}, "b": {1, 3}, "c": {2, 4}}
    oav = {"a": {1: 1000.0, 2: 1.0}, "b": {1: 1000.0}, "c": {2: 1.0}}
    best = {a: b for a, b, *_ in top_k_similar(data, k=1, oav=oav)}
    assert best["a"] == "b"


def test_compound_without_concentration_falls_back_to_idf():
    idf = {1: 0.5, 2: 2.0}
    weights = item_weights({1, 2}, idf, {1: 9.0})
    assert weights == {1: math.log1p(9.0), 2: 2.0}


def test_compare_reports_shared_contributions():
    result = compare({1: 2.0, 2: 1.0}, {1: 1.0, 3: 1.0})
    assert result.shared == {1: 1.0}
    assert result.shared_count == 1
    assert math.isclose(result.score, 1.0 / (2.0 + 1.0 + 1.0))
