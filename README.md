# Flavour Knowledge Graph

A knowledge graph of ingredients and the flavour compounds they contain, with a similarity search and a graph explorer on top.

## Layout

```
backend/flavour_graph/
  schema.py        graph model: constraints and indexes
  ingest/          source adapters -> normalise -> upsert into Neo4j
  similarity/      derives SIMILAR_TO edges from CONTAINS edges
  api/             read-only FastAPI layer
frontend/          Next.js explorer (search, similar list, graph view)
data/sample/       tiny illustrative dataset
data/raw/          downloaded source snapshots (not committed)
```

## Graph model

An ingredient is the parent of its preparations: Onion → Raw onion, Grilled onion, Sautéed onion,
Caramelised onion, Pickled onion. Compounds attach to the preparation, because cooking changes them.
Sources that don't name a technique load as the `raw` preparation.

```
(:Ingredient)-[:PREPARED_AS]->(:Preparation {id: "onion:caramelised", technique})
(:Preparation)-[:USES_TECHNIQUE]->(:Technique)
(:Preparation)-[:CONTAINS {concentration, unit, source}]->(:Compound)
(:Compound)-[:HAS_DESCRIPTOR]->(:Descriptor)                       # taste / aroma words
(:Ingredient)-[:IN_CATEGORY]->(:Category)
(:Preparation)-[:SIMILAR_TO {score, shared_count}]->(:Preparation) # derived, never between siblings
```

## Similarity

Each preparation is a weighted set of compounds. A compound weighs `log(1 + OAV)` (odour activity
value: concentration over odour threshold) when its concentration and the compound's
`odor_threshold_ppb` are both known, and its IDF weight otherwise, so rare compounds count more
than ubiquitous ones. Two preparations score by weighted Jaccard: the sum of each shared compound's
smaller weight over the sum of each compound's larger weight, from 0 to 1. With no concentrations
this is the IDF-weighted Jaccard over shared compounds.

The similarity job keeps each preparation's top 25 matches as `SIMILAR_TO` edges. It rewrites the
edges, and each compound's `idf`, in one transaction, so readers never see an empty rebuild.
`GET /preparations/{a}/compare/{b}` scores any pair on demand with the same weights, and lists the
shared compounds by their contribution.

## Run

```sh
cp .env.example .env
docker compose up -d                                              # Neo4j + API on :8000
docker compose exec backend python -m flavour_graph.ingest.run    # load sample data, compute similarity
cd frontend && npm run dev                                        # explorer on :3000
```

Neo4j browser: http://localhost:7474. API docs: http://localhost:8000/docs.

To load FlavorDB (about 940 ingredients and 1,800 compounds) as well as the sample:

```sh
docker compose exec backend python -m flavour_graph.ingest.run sample flavordb
```

The FlavorDB site is offline, so the adapter downloads a scraped CSV snapshot pinned to one GitHub
commit and checked against known hashes, into `data/raw/flavordb/`, the first time it runs.
FlavorDB has no concentrations or techniques, so each of its ingredients loads as a raw
preparation.

## Sensomics studies

Studies of key food odorants report concentrations and odour thresholds, which FlavorDB lacks.
A four-step pipeline turns open-access papers into rows; each step caches its output.

```sh
cd backend
python -m flavour_graph.ingest.studies find onion garlic   # Europe PMC search -> data/raw/studies/papers.csv
python -m flavour_graph.ingest.studies fetch               # full text (JATS XML)
python -m flavour_graph.ingest.studies extract --limit 10  # odorant tables -> rows, with Claude (needs ANTHROPIC_API_KEY)
python -m flavour_graph.ingest.studies match               # PubChem CIDs -> data/studies/rows.csv
```

To extract with a local model instead, serve one with [Ollama](https://ollama.com):

```sh
ollama pull qwen3:8b
python -m flavour_graph.ingest.studies extract --backend ollama --limit 2   # or --model <name>
```

The local model is held to the same row schema through Ollama's structured outputs. A local
model writes around 15 tokens a second, so tables go in parts of 8 body rows, each answer capped
at 12k tokens; set `OLLAMA_ROWS_PER_PART`, `OLLAMA_MAX_TOKENS`, `OLLAMA_NUM_CTX`, `OLLAMA_MODEL` or
`OLLAMA_URL` to change that. Each row records the model that extracted it in the `model` column.
A pilot with `qwen3:8b` on 15 papers took about 3.7 hours on an M1 Pro; it reads clean odorant
tables well but is weak at skipping non-odorant tables and non-food samples, so review its rows.

Review `data/studies/rows.csv` before loading: check rows against `source_cell`, set `status` to
`reject` for wrong ones, and fill in `cid` for `unmatched` ones. Re-running `match` only adds new
rows, so review edits are kept. Every paper that any row is derived from is credited in `data/studies/credits.csv` (authors,
title, journal, year, licence, link). `extract` adds a paper as soon as it yields a row, and the
`studies` source refuses to load rows from an uncredited paper. Check the licence column before
commercial use: some open-access papers are CC BY-NC or CC BY-NC-ND.

Then load it with the other sources:

```sh
docker compose exec backend python -m flavour_graph.ingest.run sample flavordb studies
```

## Food names and aliases

Sources name the same food differently, so every ingredient resolves through `data/aliases.csv`
before sources merge. A row maps a name to an ingredient, and can also set a display name, the
preparation the name implies, and a source it applies to:

```csv
alias,ingredient_id,name,technique,source,note
allium sativum,garlic,,,,scientific name
black garlic,garlic,,aged,,garlic aged under heat and humidity
bread,black-garlic-bread,Black garlic bread,,doi:10.1038/s41598-026-47739-5,this study's bread is made with black garlic
```

A row scoped to one source, such as a study's DOI, corrects that source without touching the
others; FlavorDB's plain bread stays plain. Each ingest lists the ingredients that only studies
name, which are either new foods or missing aliases.

Loading only ever adds, so after changing aliases or dropping data, rebuild the graph:

```sh
docker compose exec backend python -m flavour_graph.ingest.run --rebuild sample flavordb studies
```

`--rebuild` reads and merges every source first, and only then clears the graph and loads it.

## Tests

```sh
cd backend && python3 -m venv .venv && .venv/bin/pip install -U pip && .venv/bin/pip install -e ".[dev]" && .venv/bin/pytest
```

## Next steps

- Suggest alias candidates (FlavorDB synonyms, scientific names, fuzzy matches) for review.
- Add FooDB concentrations and odour thresholds; scoring already uses them once present.
