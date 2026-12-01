"""Pull tables out of JATS full text, and pick the ones likely to hold odorant data."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

# Words in a caption or table that suggest odorant concentrations or odour activity values.
ODORANT_TABLE = re.compile(
    r"odou?r|aroma|odorant|\bOAVs?\b|dilution factor|\bFD\b|concentration|[µμ]g\s*/|ng\s*/",
    re.IGNORECASE,
)


@dataclass
class Table:
    label: str  # e.g. "Table 2"
    caption: str
    footnotes: str
    xml: str  # the <table> element, serialised


def _text(element) -> str:
    return " ".join("".join(element.itertext()).split()) if element is not None else ""


def tables(jats: str) -> list[Table]:
    """Every table in the paper that has cells. Tables published only as images are skipped."""
    found = []
    for wrap in ET.fromstring(jats).iter("table-wrap"):
        table = wrap.find(".//table")
        if table is None:
            continue
        found.append(
            Table(
                label=_text(wrap.find("label")),
                caption=_text(wrap.find("caption")),
                footnotes=_text(wrap.find("table-wrap-foot")),
                xml=ET.tostring(table, encoding="unicode"),
            )
        )
    return found


def is_odorant_table(table: Table) -> bool:
    return bool(ODORANT_TABLE.search(f"{table.caption} {table.xml}"))
