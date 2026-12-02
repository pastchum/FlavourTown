"""Turn each paper's odorant tables into rows with a language model.

Two extractors share one prompt and one row schema: Claude through the Anthropic API (the
default), or a local model served by Ollama. Each row records the model that extracted it, so
reviewers can tell them apart.

A paper's rows file is written once all its tables are done, and papers with a rows file are
skipped on re-runs. Delete a paper's rows file to extract it again. A paper is added to
data/studies/credits.csv as soon as any row is derived from it.
"""

from __future__ import annotations

import json
from typing import Any, Literal, Optional, Protocol

import anthropic
import httpx
from pydantic import BaseModel, ValidationError

from ...config import settings
from . import rows_dir, xml_dir
from .credits import credit
from .find import read_papers
from .tables import Table, is_odorant_table, split, tables

CLAUDE_MODEL = "claude-opus-5-5"

SYSTEM = """You extract odorant data from tables in food chemistry papers. Return one row per \
compound per food sample in the table.

- food: the base ingredient that was analysed, singular and lowercase, e.g. "onion", not \
"fried onion" or "Allium cepa". A treatment applied to the food (a marinade, a tea extract, a \
spice) is part of the sample, not the food.
- preparation: how the sample was prepared, in one or two lowercase words: "raw" when fresh or \
untreated, otherwise e.g. "fried", "roasted", "boiled", "caramelised".
- sample: the sample's column heading or description as printed, e.g. "red onion, fried 10 min".
- concentration and unit: the value for that sample, and its unit as stated in the headers or \
footnotes, e.g. "µg/kg". Use the mean when a value is given as mean ± SD. Use null for n.d., \
traces, values below the limit of quantification, or when the table gives no concentration.
- odor_threshold, threshold_unit, threshold_medium: only when the table states a threshold for \
the compound. The medium is "water", "air", "oil" or "other".
- oav: the odour activity value, when the table states one. An OAV is not a concentration: when \
a table gives only OAVs, leave concentration and unit null.
- source_cell: the concentration cell exactly as printed, or the compound's row label when there \
is no concentration.

Never compute, estimate or convert a value: copy what the table states. A compound is a named \
chemical; sensory scores, panel ratings and odour descriptions are not compounds. If the table \
holds no odorant data, or its samples aren't foods (e.g. human urine, breath or milk), return no \
rows."""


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


def prompt(table: Table, paper: dict[str, str]) -> str:
    # The title names the food when a table's own caption doesn't.
    part = f" ({table.part}, header repeated)" if table.part else ""
    return (
        f"Paper: {paper['title']} ({paper['doi']})\n{table.label}{part}: {table.caption}\n"
        f"Footnotes: {table.footnotes}\n\n{table.xml}"
    )


class Extractor(Protocol):
    model: str

    def rows(self, table: Table, paper: dict[str, str]) -> list[OdorantRow]: ...


class ClaudeExtractor:
    def __init__(self, model: str = CLAUDE_MODEL, client: Any = None) -> None:
        self.model = model
        self.client = client or anthropic.Anthropic()

    def rows(self, table: Table, paper: dict[str, str]) -> list[OdorantRow]:
        with self.client.beta.messages.stream(
            model=self.model,
            max_tokens=64000,
            # On a policy decline, the API retries on its default fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "high"},
            output_format=TableRows,
            system=SYSTEM,
            messages=[{"role": "user", "content": prompt(table, paper)}],
        ) as stream:
            message = stream.get_final_message()
        if message.stop_reason != "end_turn" or message.parsed_output is None:
            print(f"  {table.label}: skipped ({message.stop_reason})")
            return []
        return message.parsed_output.rows


class OllamaExtractor:
    """A local model served by Ollama, held to the row schema by Ollama's structured outputs.

    Tables go in parts of a few body rows each: a local model writes around 15 tokens a second,
    so one long table as a single answer takes hours, and a capped answer can't loop forever.
    """

    def __init__(
        self,
        model: Optional[str] = None,
        url: Optional[str] = None,
        num_ctx: Optional[int] = None,
    ) -> None:
        self.model = model or settings.ollama_model
        self.url = url or settings.ollama_url
        self.num_ctx = num_ctx or settings.ollama_num_ctx

    def rows(self, table: Table, paper: dict[str, str]) -> list[OdorantRow]:
        rows = []
        for part in split(table, settings.ollama_rows_per_part):
            rows.extend(self.part_rows(part, paper))
        return rows

    def part_rows(self, table: Table, paper: dict[str, str]) -> list[OdorantRow]:
        response = httpx.post(
            f"{self.url}/api/chat",
            json={
                "model": self.model,
                "stream": False,
                "think": False,
                "format": TableRows.model_json_schema(),
                "options": {
                    "temperature": 0,
                    "num_ctx": self.num_ctx,
                    "num_predict": settings.ollama_max_tokens,
                },
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": prompt(table, paper)},
                ],
            },
            timeout=None,  # bounded by num_predict; a part can still take minutes
        )
        response.raise_for_status()
        body = response.json()
        if body.get("done_reason") != "stop":
            print(f"  {table.label} {table.part}: skipped ({body.get('done_reason')})")
            return []
        try:
            return TableRows.model_validate_json(body["message"]["content"]).rows
        except ValidationError:
            print(f"  {table.label} {table.part}: skipped (output didn't match the row schema)")
            return []


def extractor_for(backend: str, model: Optional[str] = None) -> Extractor:
    if backend == "ollama":
        return OllamaExtractor(model=model)
    return ClaudeExtractor(model=model or CLAUDE_MODEL)


def extract_paper(extractor: Extractor, paper: dict[str, str], jats: str) -> list[str]:
    """One JSON line per row extracted from the paper's odorant tables."""
    lines = []
    for table in tables(jats):
        if not is_odorant_table(table):
            continue
        for row in extractor.rows(table, paper):
            record = {
                "doi": paper["doi"],
                "pmcid": paper["pmcid"],
                "table": table.label,
                "model": extractor.model,
            }
            lines.append(json.dumps({**record, **row.model_dump()}, ensure_ascii=False))
    return lines


def extract(
    limit: Optional[int] = None,
    backend: str = "claude",
    model: Optional[str] = None,
    extractor: Optional[Extractor] = None,
) -> None:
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
            # Built on first use, so a run that only credits earlier papers needs no API key.
            extractor = extractor or extractor_for(backend, model)
            lines = extract_paper(extractor, paper, source.read_text(encoding="utf-8"))
            out.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
            print(f"{paper['pmcid']}: {len(lines)} rows")
            done += 1
        if out.read_text(encoding="utf-8").strip():
            credit(paper)
