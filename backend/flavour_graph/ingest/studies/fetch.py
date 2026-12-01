"""Download each listed paper's full text as JATS XML from Europe PMC."""

from __future__ import annotations

import httpx

from . import xml_dir
from .find import read_papers

FULLTEXT_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"


def fetch() -> None:
    """Fetch full text for papers in papers.csv, skipping files that already exist."""
    xml_dir().mkdir(parents=True, exist_ok=True)
    for paper in read_papers():
        path = xml_dir() / f"{paper['pmcid']}.xml"
        if path.exists():
            continue
        response = httpx.get(FULLTEXT_URL.format(pmcid=paper["pmcid"]), timeout=60)
        if response.status_code == 404:
            # Listed as open access, but Europe PMC holds no XML for it.
            print(f"{paper['pmcid']}: no full text")
            continue
        response.raise_for_status()
        path.write_bytes(response.content)
        print(f"{paper['pmcid']}: fetched")
