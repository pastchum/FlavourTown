"""Normalised records every source adapter must produce."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

# Sources that report an ingredient without saying how it was prepared describe it raw.
DEFAULT_TECHNIQUE = "raw"


@dataclass
class CompoundRecord:
    cid: int  # PubChem CID, the canonical key
    name: str
    smiles: Optional[str] = None
    descriptors: list[str] = field(default_factory=list)
    odor_threshold_ppb: Optional[float] = None  # odour detection threshold, in ppb


@dataclass
class ContainsRecord:
    cid: int
    source: str
    concentration: Optional[float] = None
    unit: Optional[str] = None  # see similarity.scoring.PPB_PER_UNIT for units scoring reads


@dataclass
class PreparationRecord:
    """One way of preparing an ingredient, e.g. caramelised onion. Compounds attach here."""

    technique: str  # e.g. "caramelised", normalised by normalize.normalize_technique
    contains: list[ContainsRecord] = field(default_factory=list)
    name: Optional[str] = None  # display name; defaults to "<Technique> <ingredient>"


@dataclass
class IngredientRecord:
    id: str  # stable slug, e.g. "onion"
    name: str
    category: Optional[str] = None
    aliases: list[str] = field(default_factory=list)
    preparations: list[PreparationRecord] = field(default_factory=list)
    # Where the record came from, e.g. "flavordb" or a study's "doi:..."; aliases can be scoped
    # to one source. A source emits one tag; merged records collect every contributor's.
    sources: list[str] = field(default_factory=list)


@dataclass
class Dataset:
    ingredients: list[IngredientRecord] = field(default_factory=list)
    compounds: list[CompoundRecord] = field(default_factory=list)
