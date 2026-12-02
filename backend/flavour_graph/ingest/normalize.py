"""Name clean-up and entity resolution across sources.

Food names resolve through data/aliases.csv, a curated table with one row per name:

    alias          a food name as a source writes it, matched ignoring case and spacing
    ingredient_id  the ingredient it means, e.g. "garlic"
    name           display name, for an ingredient the alias creates (optional)
    technique      the preparation the name implies, e.g. "black garlic" is aged garlic (optional)
    source         one source the alias applies to, e.g. a study's "doi:..."; blank for all
    note           why, for reviewers

A source-scoped alias corrects one source without touching the others: a study that calls black
garlic bread "bread" can be moved off FlavorDB's plain bread.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..config import settings
from .models import DEFAULT_TECHNIQUE, Dataset, IngredientRecord, PreparationRecord

# Spelling variants sources use for the same technique.
TECHNIQUE_ALIASES = {
    "caramelized": "caramelised",
    "sautéed": "sauteed",
    "saute": "sauteed",
    "sauté": "sauteed",
    "fresh": "raw",
    "uncooked": "raw",
    "untreated": "raw",
    "dry": "dried",
    "dehydrated": "dried",
}


@dataclass(frozen=True)
class Alias:
    ingredient_id: str
    name: Optional[str] = None
    technique: Optional[str] = None


# (alias key, source) -> Alias; source is "" for aliases that apply to every source.
Aliases = dict[tuple[str, str], Alias]


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def normalize_descriptor(term: str) -> str:
    return term.strip().lower()


def normalize_technique(term: str) -> str:
    term = term.strip().lower()
    return TECHNIQUE_ALIASES.get(term, term)


def alias_key(name: str) -> str:
    return " ".join(name.lower().split())


def aliases_csv() -> Path:
    return settings.data_dir / "aliases.csv"


def load_aliases(path: Optional[Path] = None) -> Aliases:
    path = path or aliases_csv()
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {
            (alias_key(row["alias"]), row["source"].strip()): Alias(
                ingredient_id=row["ingredient_id"].strip(),
                name=row["name"].strip() or None,
                technique=normalize_technique(row["technique"]) or None,
            )
            for row in csv.DictReader(f)
            if row["alias"].strip()
        }


def resolve(ingredient: IngredientRecord, aliases: Aliases) -> bool:
    """Point the record at the ingredient its name is an alias for; False when none matches.

    An alias scoped to one of the record's sources wins over an unscoped one. A technique the
    alias implies replaces the default "raw", never a technique the source stated.
    """
    key = alias_key(ingredient.name)
    scoped = [aliases[(key, s)] for s in ingredient.sources if (key, s) in aliases]
    alias = scoped[0] if scoped else aliases.get((key, ""))
    if alias is None:
        return False
    if not scoped and alias.ingredient_id != ingredient.id:
        # A true synonym: keep it searchable on the ingredient it now names.
        ingredient.aliases = sorted(set(ingredient.aliases) | {key})
    ingredient.id = alias.ingredient_id
    ingredient.name = alias.name or ingredient.name
    if alias.technique:
        for p in ingredient.preparations:
            if normalize_technique(p.technique) == DEFAULT_TECHNIQUE:
                p.technique = alias.technique
    return True


def preparation_id(ingredient_id: str, technique: str) -> str:
    """Stable key for a preparation, e.g. "onion:caramelised"."""
    return f"{ingredient_id}:{slugify(technique)}"


def preparation_name(ingredient_name: str, technique: str) -> str:
    return f"{technique.capitalize()} {ingredient_name.lower()}"


def _merge_preparations(ingredient: IngredientRecord, incoming: list[PreparationRecord]) -> None:
    by_technique = {p.technique: p for p in ingredient.preparations}
    for p in incoming:
        p.technique = normalize_technique(p.technique)
        if p.technique in by_technique:
            existing = by_technique[p.technique]
            existing.contains.extend(p.contains)
            existing.name = existing.name or p.name
        else:
            by_technique[p.technique] = p
    ingredient.preparations = list(by_technique.values())


def merge(datasets: list[Dataset], aliases: Optional[Aliases] = None) -> Dataset:
    """Merge sources into one dataset.

    Ingredients resolve through the alias table first, then merge on id; their preparations
    merge on technique, and compounds on CID.
    """
    aliases = load_aliases() if aliases is None else aliases
    compounds = {}
    ingredients: dict[str, IngredientRecord] = {}
    for ds in datasets:
        for c in ds.compounds:
            c.descriptors = sorted({normalize_descriptor(d) for d in c.descriptors})
            if c.cid in compounds:
                existing = compounds[c.cid]
                existing.descriptors = sorted(set(existing.descriptors) | set(c.descriptors))
                existing.smiles = existing.smiles or c.smiles
                if existing.odor_threshold_ppb is None:
                    existing.odor_threshold_ppb = c.odor_threshold_ppb
            else:
                compounds[c.cid] = c
        for i in ds.ingredients:
            resolve(i, aliases)
            if i.id in ingredients:
                existing = ingredients[i.id]
                existing.aliases = sorted(set(existing.aliases) | set(i.aliases))
                existing.sources = sorted(set(existing.sources) | set(i.sources))
                existing.category = existing.category or i.category
                _merge_preparations(existing, i.preparations)
            else:
                incoming, i.preparations = i.preparations, []
                _merge_preparations(i, incoming)
                ingredients[i.id] = i
    return Dataset(ingredients=list(ingredients.values()), compounds=list(compounds.values()))
