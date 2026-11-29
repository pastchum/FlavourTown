"""Name clean-up and entity resolution across sources."""

from __future__ import annotations

import re

from .models import Dataset, IngredientRecord, PreparationRecord

# Spelling variants sources use for the same technique.
TECHNIQUE_ALIASES = {
    "caramelized": "caramelised",
    "sautéed": "sauteed",
    "saute": "sauteed",
    "sauté": "sauteed",
    "fresh": "raw",
    "uncooked": "raw",
}


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def normalize_descriptor(term: str) -> str:
    return term.strip().lower()


def normalize_technique(term: str) -> str:
    term = term.strip().lower()
    return TECHNIQUE_ALIASES.get(term, term)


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


def merge(datasets: list[Dataset]) -> Dataset:
    """Merge sources into one dataset.

    Compounds merge on CID. Ingredients merge on id, and their preparations on technique.
    TODO: resolve ingredient aliases through a curated table (data/aliases.csv) so that
    "tomato" and "tomato, raw" from different sources land on the same node.
    """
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
            if i.id in ingredients:
                existing = ingredients[i.id]
                existing.aliases = sorted(set(existing.aliases) | set(i.aliases))
                existing.category = existing.category or i.category
                _merge_preparations(existing, i.preparations)
            else:
                incoming, i.preparations = i.preparations, []
                _merge_preparations(i, incoming)
                ingredients[i.id] = i
    return Dataset(ingredients=list(ingredients.values()), compounds=list(compounds.values()))
