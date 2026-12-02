"""Pull tables out of JATS full text, and pick the ones likely to hold odorant data."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace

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
    part: str = ""  # e.g. "rows 9-16 of 80", when the table was split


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


def split(table: Table, rows_per_part: int) -> list[Table]:
    """The table cut into parts of at most `rows_per_part` body rows, each repeating the header.

    Small models write long tables slowly and can loop on them; parts keep each answer short.
    Tables without a <thead> take their first row as the header.
    """
    element = ET.fromstring(table.xml)
    thead = element.find("thead")
    if thead is not None:
        header = list(thead.iter("tr"))
        body = [tr for tr in element.iter("tr") if tr not in header]
    else:
        rows = list(element.iter("tr"))
        header, body = rows[:1], rows[1:]
    if len(body) <= rows_per_part:
        return [table]
    parts = []
    for start in range(0, len(body), rows_per_part):
        chunk = body[start : start + rows_per_part]
        part = ET.Element("table")
        ET.SubElement(part, "thead").extend(header)
        ET.SubElement(part, "tbody").extend(chunk)
        parts.append(
            replace(
                table,
                xml=ET.tostring(part, encoding="unicode"),
                part=f"rows {start + 1}-{start + len(chunk)} of {len(body)}",
            )
        )
    return parts
