"""Idempotent upserts into Neo4j."""

from __future__ import annotations

from dataclasses import asdict

from .. import db
from .models import Dataset
from .normalize import preparation_id, preparation_name

# Graphs loaded before preparations existed hung compounds and similarity off Ingredient.
DROP_INGREDIENT_LEVEL_EDGES = """
MATCH (:Ingredient)-[r:CONTAINS|SIMILAR_TO]->()
DELETE r
"""

UPSERT_COMPOUNDS = """
UNWIND $rows AS row
MERGE (c:Compound {cid: row.cid})
SET c.name = row.name, c.smiles = row.smiles, c.odor_threshold_ppb = row.odor_threshold_ppb
WITH c, row
UNWIND row.descriptors AS descriptor
MERGE (d:Descriptor {name: descriptor})
MERGE (c)-[:HAS_DESCRIPTOR]->(d)
"""

UPSERT_INGREDIENTS = """
UNWIND $rows AS row
MERGE (i:Ingredient {id: row.id})
SET i.name = row.name, i.aliases = row.aliases
FOREACH (_ IN CASE WHEN row.category IS NULL THEN [] ELSE [1] END |
  MERGE (cat:Category {name: row.category})
  MERGE (i)-[:IN_CATEGORY]->(cat))
"""

UPSERT_PREPARATIONS = """
UNWIND $rows AS row
MATCH (i:Ingredient {id: row.ingredient_id})
MERGE (p:Preparation {id: row.id})
SET p.name = row.name, p.technique = row.technique
MERGE (i)-[:PREPARED_AS]->(p)
MERGE (t:Technique {name: row.technique})
MERGE (p)-[:USES_TECHNIQUE]->(t)
WITH p, row
UNWIND row.contains AS edge
MATCH (c:Compound {cid: edge.cid})
MERGE (p)-[r:CONTAINS {source: edge.source}]->(c)
SET r.concentration = edge.concentration, r.unit = edge.unit
"""

# How many distinct ingredients carry a compound in any preparation; rarer reads as more telling.
UPDATE_INGREDIENT_COUNTS = """
MATCH (c:Compound)
SET c.ingredient_count = COUNT {
  MATCH (i:Ingredient)-[:PREPARED_AS]->(:Preparation)-[:CONTAINS]->(c)
  RETURN DISTINCT i
}
"""


def preparation_rows(dataset: Dataset) -> list[dict]:
    return [
        {
            "id": preparation_id(i.id, p.technique),
            "ingredient_id": i.id,
            "technique": p.technique,
            "name": p.name or preparation_name(i.name, p.technique),
            "contains": [asdict(c) for c in p.contains],
        }
        for i in dataset.ingredients
        for p in i.preparations
    ]


def clear() -> None:
    """Delete every node and edge. Readers see an empty graph until the next load finishes."""
    db.write("MATCH (n) DETACH DELETE n")


def load(dataset: Dataset) -> None:
    db.write(DROP_INGREDIENT_LEVEL_EDGES)
    db.write(UPSERT_COMPOUNDS, rows=[asdict(c) for c in dataset.compounds])
    db.write(
        UPSERT_INGREDIENTS,
        rows=[
            {"id": i.id, "name": i.name, "aliases": i.aliases, "category": i.category}
            for i in dataset.ingredients
        ],
    )
    db.write(UPSERT_PREPARATIONS, rows=preparation_rows(dataset))
    db.write(UPDATE_INGREDIENT_COUNTS)
