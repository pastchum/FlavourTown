"""Sensomics studies: key odorants with concentrations, extracted from open-access papers.

Each step caches its output, so re-runs skip work already done:

1. find     Europe PMC search             -> data/raw/studies/papers.csv
2. fetch    full text as JATS XML         -> data/raw/studies/xml/<pmcid>.xml
3. extract  odorant tables -> Claude      -> data/raw/studies/rows/<pmcid>.jsonl
4. match    compound names -> PubChem CID -> data/studies/rows.csv

data/studies/rows.csv is reviewed by hand and committed. sources/studies.py reads only that
file, so ingestion never calls the network or the model.

Every paper that any row is derived from is credited in data/studies/credits.csv, also committed.
extract adds a paper there as soon as it yields a row, and sources/studies.py refuses to load
rows from a paper that isn't credited.

Run a step with: python -m flavour_graph.ingest.studies <step> [args]
"""

from __future__ import annotations

from pathlib import Path

from ...config import settings


def raw_dir() -> Path:
    return settings.data_dir / "raw" / "studies"


def papers_csv() -> Path:
    return raw_dir() / "papers.csv"


def xml_dir() -> Path:
    return raw_dir() / "xml"


def rows_dir() -> Path:
    return raw_dir() / "rows"


def pubchem_cache() -> Path:
    return raw_dir() / "pubchem.json"


def reviewed_csv() -> Path:
    return settings.data_dir / "studies" / "rows.csv"


def credits_csv() -> Path:
    return settings.data_dir / "studies" / "credits.csv"
