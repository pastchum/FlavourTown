"""Graph schema: constraints and indexes.

An Ingredient is the parent of its Preparations (raw onion, caramelised onion, ...).
Compounds hang off the Preparation, because cooking changes which compounds are present.

Nodes:  (:Ingredient {id, name, aliases})            (:Category {name})
        (:Preparation {id, name, technique})          (:Technique {name})
        (:Compound {cid, name, smiles, odor_threshold_ppb, ingredient_count, idf})
        (:Descriptor {name})
Edges:  (:Ingredient)-[:PREPARED_AS]->(:Preparation)
        (:Preparation)-[:USES_TECHNIQUE]->(:Technique)
        (:Preparation)-[:CONTAINS {concentration, unit, source}]->(:Compound)
        (:Compound)-[:HAS_DESCRIPTOR]->(:Descriptor)
        (:Ingredient)-[:IN_CATEGORY]->(:Category)
        (:Preparation)-[:SIMILAR_TO {score, shared_count}]->(:Preparation)   derived, see similarity/
"""

from . import db

STATEMENTS = [
    "CREATE CONSTRAINT ingredient_id IF NOT EXISTS FOR (i:Ingredient) REQUIRE i.id IS UNIQUE",
    "CREATE CONSTRAINT preparation_id IF NOT EXISTS FOR (p:Preparation) REQUIRE p.id IS UNIQUE",
    "CREATE CONSTRAINT technique_name IF NOT EXISTS FOR (t:Technique) REQUIRE t.name IS UNIQUE",
    "CREATE CONSTRAINT compound_cid IF NOT EXISTS FOR (c:Compound) REQUIRE c.cid IS UNIQUE",
    "CREATE CONSTRAINT descriptor_name IF NOT EXISTS FOR (d:Descriptor) REQUIRE d.name IS UNIQUE",
    "CREATE CONSTRAINT category_name IF NOT EXISTS FOR (c:Category) REQUIRE c.name IS UNIQUE",
    # Fulltext indexes cannot be altered in place; drop the pre-Preparation version.
    "DROP INDEX entity_search IF EXISTS",
    (
        "CREATE FULLTEXT INDEX entity_search_v2 IF NOT EXISTS "
        "FOR (n:Ingredient|Preparation|Compound) ON EACH [n.name, n.aliases]"
    ),
]


def apply_schema() -> None:
    for statement in STATEMENTS:
        db.write(statement)
