"""Recompute SIMILAR_TO edges between Preparations from their CONTAINS edges.

Run after every ingestion. Preparations of the same ingredient are not matched to each other:
"caramelised onion is like raw onion" says nothing new.

The old edges are deleted and the new ones written in one transaction, so a reader never sees
a preparation with no matches mid-rebuild. The same transaction stores each compound's IDF
weight, which the API's on-demand comparison reads.
"""

from __future__ import annotations

from .. import db
from ..config import settings
from .scoring import OdorActivity, idf_weights, odor_activity, top_k_similar

FETCH = """
MATCH (i:Ingredient)-[:PREPARED_AS]->(p:Preparation)-[r:CONTAINS]->(c:Compound)
RETURN p.id AS id, i.id AS ingredient_id,
       collect({cid: c.cid, concentration: r.concentration, unit: r.unit,
                threshold_ppb: c.odor_threshold_ppb}) AS contains
"""

CLEAR = "MATCH (:Preparation)-[r:SIMILAR_TO]->(:Preparation) DELETE r"

CLEAR_IDF = "MATCH (c:Compound) REMOVE c.idf"

WRITE_IDF = """
UNWIND $rows AS row
MATCH (c:Compound {cid: row.cid})
SET c.idf = row.idf
"""

WRITE = """
UNWIND $rows AS row
MATCH (a:Preparation {id: row.source}), (b:Preparation {id: row.target})
MERGE (a)-[r:SIMILAR_TO]->(b)
SET r.score = row.score, r.shared_count = row.shared_count
"""


def collect_inputs(
    fetched: list[dict],
) -> tuple[dict[str, set[int]], dict[str, str], OdorActivity]:
    """Compound sets, ingredient groups and odour activities from FETCH rows.

    A compound reported by several sources keeps its highest odour activity.
    """
    compounds: dict[str, set[int]] = {}
    groups: dict[str, str] = {}
    oav: OdorActivity = {}
    for row in fetched:
        pid = row["id"]
        groups[pid] = row["ingredient_id"]
        compounds[pid] = {edge["cid"] for edge in row["contains"]}
        for edge in row["contains"]:
            value = odor_activity(edge["concentration"], edge["unit"], edge["threshold_ppb"])
            if value is not None:
                known = oav.setdefault(pid, {})
                known[edge["cid"]] = max(value, known.get(edge["cid"], 0.0))
    return compounds, groups, oav


def run() -> int:
    compounds, groups, oav = collect_inputs(db.read(FETCH))
    edges = top_k_similar(compounds, settings.similarity_top_k, groups, oav)
    rows = [
        {"source": a, "target": b, "score": score, "shared_count": shared}
        for a, b, score, shared in edges
    ]
    idf_rows = [{"cid": cid, "idf": w} for cid, w in idf_weights(compounds).items()]
    db.write_all(
        [
            (CLEAR, {}),
            (WRITE, {"rows": rows}),
            (CLEAR_IDF, {}),
            (WRITE_IDF, {"rows": idf_rows}),
        ]
    )
    return len(rows)


def main() -> None:
    print(f"Wrote {run()} SIMILAR_TO edges")
    db.close_driver()


if __name__ == "__main__":
    main()
