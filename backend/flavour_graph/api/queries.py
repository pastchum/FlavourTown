"""All Cypher the API runs. Parameterised; the frontend never sends Cypher."""

SEARCH = """
CALL db.index.fulltext.queryNodes('entity_search_v2', $q) YIELD node, score
RETURN labels(node)[0] AS type,
       coalesce(node.id, toString(node.cid)) AS id,
       node.name AS name,
       score
ORDER BY score DESC
LIMIT $limit
"""

# An ingredient with each of its preparations and the compounds that preparation carries.
INGREDIENT = """
MATCH (i:Ingredient {id: $id})
OPTIONAL MATCH (i)-[:IN_CATEGORY]->(cat:Category)
CALL (i) {
  MATCH (i)-[:PREPARED_AS]->(p:Preparation)
  CALL (p) {
    MATCH (p)-[:CONTAINS]->(c:Compound)
    OPTIONAL MATCH (c)-[:HAS_DESCRIPTOR]->(d:Descriptor)
    WITH c, collect(d.name) AS descriptors
    RETURN collect({cid: c.cid, name: c.name, descriptors: descriptors}) AS compounds
  }
  WITH p, compounds ORDER BY p.technique
  RETURN collect({id: p.id, name: p.name, technique: p.technique, compounds: compounds})
         AS preparations
}
RETURN i.id AS id, i.name AS name, i.aliases AS aliases, cat.name AS category, preparations
"""

PREPARATION = """
MATCH (i:Ingredient)-[:PREPARED_AS]->(p:Preparation {id: $id})
OPTIONAL MATCH (i)-[:IN_CATEGORY]->(cat:Category)
CALL (p) {
  MATCH (p)-[:CONTAINS]->(c:Compound)
  OPTIONAL MATCH (c)-[:HAS_DESCRIPTOR]->(d:Descriptor)
  WITH c, collect(d.name) AS descriptors
  RETURN collect({cid: c.cid, name: c.name, descriptors: descriptors}) AS compounds
}
RETURN p.id AS id, p.name AS name, p.technique AS technique,
       i.id AS ingredient_id, i.name AS ingredient_name, cat.name AS category, compounds
"""

SIMILAR = """
MATCH (:Preparation {id: $id})-[r:SIMILAR_TO]->(other:Preparation)<-[:PREPARED_AS]-(i:Ingredient)
OPTIONAL MATCH (i)-[:IN_CATEGORY]->(cat:Category)
RETURN other.id AS id, other.name AS name, other.technique AS technique,
       i.id AS ingredient_id, cat.name AS category,
       r.score AS score, r.shared_count AS shared_count
ORDER BY r.score DESC
LIMIT $limit
"""

# One row per requested preparation, with what scoring needs for each compound.
COMPARE = """
UNWIND $ids AS pid
MATCH (i:Ingredient)-[:PREPARED_AS]->(p:Preparation {id: pid})
CALL (p) {
  OPTIONAL MATCH (p)-[r:CONTAINS]->(c:Compound)
  WITH c, r, COLLECT { MATCH (c)-[:HAS_DESCRIPTOR]->(d:Descriptor) RETURN d.name } AS descriptors
  RETURN collect(CASE WHEN c IS NULL THEN null ELSE
           {cid: c.cid, name: c.name, descriptors: descriptors, idf: c.idf,
            threshold_ppb: c.odor_threshold_ppb, concentration: r.concentration, unit: r.unit}
         END) AS compounds
}
RETURN p.id AS id, p.name AS name, i.id AS ingredient_id, compounds
"""

SHARED = """
MATCH (:Preparation {id: $a})-[:CONTAINS]->(c:Compound)<-[:CONTAINS]-(:Preparation {id: $b})
OPTIONAL MATCH (c)-[:HAS_DESCRIPTOR]->(d:Descriptor)
RETURN c.cid AS cid, c.name AS name, c.ingredient_count AS ingredient_count,
       collect(d.name) AS descriptors
ORDER BY c.ingredient_count ASC
"""
