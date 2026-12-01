"""Find open-access sensomics papers on Europe PMC, one search per food.

Each paper's citation (authors, journal, year, licence) is kept with it, so a paper can be
credited as soon as anything is derived from it.
"""

from __future__ import annotations

import csv
import html
import re

import httpx

from . import papers_csv

SEARCH_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

# Methods that report key odorants with concentrations or odour activity values.
METHOD_TERMS = [
    '"aroma extract dilution analysis"',
    '"odor activity value"',
    '"odour activity value"',
    '"key odorants"',
    '"aroma-active"',
    '"gas chromatography-olfactometry"',
    '"GC-O"',
]

FIELDS = ["pmcid", "doi", "food", "authors", "title", "journal", "year", "license"]


def query(food: str) -> str:
    methods = " OR ".join(METHOD_TERMS)
    # Matching the food in the abstract too pulls in dishes and studies that only mention it.
    return f'({methods}) AND TITLE:"{food}" AND OPEN_ACCESS:y AND HAS_FT:y'


def paper(result: dict, food: str) -> dict[str, str]:
    """A papers.csv row from a Europe PMC "core" search result."""
    journal = (result.get("journalInfo") or {}).get("journal") or {}
    return {
        "pmcid": result["pmcid"],
        "doi": result.get("doi", ""),
        "food": food,
        "authors": result.get("authorString", "").rstrip("."),
        "title": re.sub(r"<[^>]+>", "", html.unescape(result.get("title", ""))).rstrip("."),
        "journal": journal.get("title", ""),
        "year": result.get("pubYear", ""),
        "license": result.get("license", ""),
    }


def search(food: str, limit: int) -> list[dict[str, str]]:
    response = httpx.get(
        SEARCH_URL,
        params={"query": query(food), "format": "json", "resultType": "core", "pageSize": limit},
        timeout=60,
    )
    response.raise_for_status()
    return [paper(r, food) for r in response.json()["resultList"]["result"] if r.get("pmcid")]


def read_papers() -> list[dict[str, str]]:
    if not papers_csv().exists():
        return []
    with open(papers_csv(), newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def find(foods: list[str], limit: int) -> None:
    """Add papers for each food to papers.csv, and refresh the citations of ones already listed."""
    papers = {p["pmcid"]: p for p in read_papers()}
    for food in foods:
        found = search(food, limit)
        new = [p for p in found if p["pmcid"] not in papers]
        for p in found:
            # A paper keeps the food it was first found for.
            papers[p["pmcid"]] = {**p, "food": papers.get(p["pmcid"], p)["food"]}
        print(f"{food}: {len(new)} new papers")
    papers_csv().parent.mkdir(parents=True, exist_ok=True)
    with open(papers_csv(), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(papers.values())
