"""Turn each paper's odorant tables into rows with Claude.

A paper's rows file is written once all its tables are done, and papers with a rows file are
skipped on re-runs. Delete a paper's rows file to extract it again. A paper is added to
data/studies/credits.csv as soon as any row is derived from it.
"""

from __future__ import annotations

import json
from typing import Any, Literal, Optional

import anthropic
from pydantic import BaseModel

from . import rows_dir, xml_dir
from .credits import credit
from .find import read_papers
from .tables import Table, is_odorant_table, tables

MODEL = "claude-opus-5-5"

SYSTEM = """You extract odorant data from tables in food chemistry papers. Return one row per \
compound per food sample in the table.

- food: the base ingredient, singular and lowercase, e.g. "onion", not "fried onion" or "Allium cepa".
- preparation: how the sample was prepared, in one or two lowercase words: "raw" when fresh or \
untreated, otherwise e.g. "fried", "roasted", "boiled", "caramelised".
- sample: the sample's column heading or description as printed, e.g. "red onion, fried 10 min".
- concentration and unit: the value for that sample, and its unit as stated in the headers or \
footnotes, e.g. "µg/kg". Use the mean when a value is given as mean ± SD. Use null for n.d., \
traces, values below the limit of quantification, or when the table gives no concentration.
- odor_threshold, threshold_unit, threshold_medium: only when the table states a threshold for \
the compound. The medium is "water", "air", "oil" or "other".
- oav: the odour activity value, when the table states one.
- source_cell: the concentration cell exactly as printed, or the compound's row label when there \
is no concentration.

Never compute, estimate or convert a value: copy what the table states. If the table holds no \
odorant data, or its samples aren't foods (e.g. human urine, breath or milk), return no rows."""


class OdorantRow(BaseModel):
    food: str
    preparation: str
    sample: str
    compound: str
    cas: Optional[str]
    concentration: Optional[float]
    unit: Optional[str]
    odor_threshold: Optional[float]
    threshold_unit: Optional[str]
    threshold_medium: Optional[Literal["water", "air", "oil", "other"]]
    oav: Optional[float]
    source_cell: str


class TableRows(BaseModel):
    rows: list[OdorantRow]


def extract_table(client: anthropic.Anthropic, table: Table, doi: str) -> list[OdorantRow]:
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=64000,
        # On a policy decline, the API retries on its default fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "high"},
        output_format=TableRows,
        system=SYSTEM,
        messages=[
            {
                "role": "user",
                "content": (
                    f"Paper: {doi}\n{table.label}: {table.caption}\n"
                    f"Footnotes: {table.footnotes}\n\n{table.xml}"
                ),
            }
        ],
    ) as stream:
        message = stream.get_final_message()
    if message.stop_reason != "end_turn" or message.parsed_output is None:
        print(f"  {table.label}: skipped ({message.stop_reason})")
        return []
    return message.parsed_output.rows


def extract_paper(client: Any, paper: dict[str, str], jats: str) -> list[str]:
    """One JSON line per row extracted from the paper's odorant tables."""
    lines = []
    for table in tables(jats):
        if not is_odorant_table(table):
            continue
        for row in extract_table(client, table, paper["doi"]):
            record = {"doi": paper["doi"], "pmcid": paper["pmcid"], "table": table.label}
            lines.append(json.dumps({**record, **row.model_dump()}, ensure_ascii=False))
    return lines


def extract(limit: Optional[int] = None, client: Any = None) -> None:
    """Extract rows for up to `limit` papers that have full text but no rows file yet.

    Every paper with at least one row, extracted now or on an earlier run, is credited.
    """
    rows_dir().mkdir(parents=True, exist_ok=True)
    done = 0
    for paper in read_papers():
        source = xml_dir() / f"{paper['pmcid']}.xml"
        out = rows_dir() / f"{paper['pmcid']}.jsonl"
        if not source.exists():
            continue
        if not out.exists():
            if limit is not None and done >= limit:
                continue
            client = client or anthropic.Anthropic()
            lines = extract_paper(client, paper, source.read_text(encoding="utf-8"))
            out.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
            print(f"{paper['pmcid']}: {len(lines)} rows")
            done += 1
        if out.read_text(encoding="utf-8").strip():
            credit(paper)
