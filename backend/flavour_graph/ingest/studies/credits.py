"""The papers FlavourTown's study data is derived from, in data/studies/credits.csv."""

from __future__ import annotations

import csv

from . import credits_csv

FIELDS = ["pmcid", "doi", "authors", "title", "journal", "year", "license", "url"]


def read_credits() -> list[dict[str, str]]:
    if not credits_csv().exists():
        return []
    with open(credits_csv(), newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def credited() -> set[str]:
    return {c["pmcid"] for c in read_credits()}


def credit(paper: dict[str, str]) -> None:
    """Add a papers.csv row to the credits, or refresh its citation. Credits are never removed."""
    entry = {field: paper.get(field, "") for field in FIELDS}
    entry["url"] = (
        f"https://doi.org/{paper['doi']}"
        if paper.get("doi")
        else f"https://europepmc.org/article/PMC/{paper['pmcid']}"
    )
    credits = {c["pmcid"]: c for c in read_credits()}
    if credits.get(entry["pmcid"]) == entry:
        return
    credits[entry["pmcid"]] = entry
    credits_csv().parent.mkdir(parents=True, exist_ok=True)
    with open(credits_csv(), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(sorted(credits.values(), key=lambda c: (c["authors"], c["year"])))
