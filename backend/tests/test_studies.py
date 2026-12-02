import csv
import json
from types import SimpleNamespace

import httpx
import pytest

from flavour_graph.config import settings
from flavour_graph.ingest import studies
from flavour_graph.ingest.sources import studies as studies_source
from flavour_graph.ingest.studies import extract as extract_step
from flavour_graph.ingest.studies import find as find_step
from flavour_graph.ingest.studies import match as match_step
from flavour_graph.ingest.studies.credits import credit, read_credits
from flavour_graph.ingest.studies.extract import (
    ClaudeExtractor,
    OdorantRow,
    OllamaExtractor,
    TableRows,
)
from flavour_graph.ingest.studies.tables import Table, is_odorant_table, split, tables

JATS = """<article><body>
<table-wrap><label>Table 1</label>
  <caption><p>Concentrations and odor activity values of key odorants in fried onion</p></caption>
  <table><thead><tr><th>Odorant</th><th>Fried (µg/kg)</th></tr></thead>
    <tbody><tr><td>dipropyl disulfide</td><td>12.5 ± 1.1</td></tr></tbody></table>
  <table-wrap-foot><fn><p>Values are means of triplicates.</p></fn></table-wrap-foot>
</table-wrap>
<table-wrap><label>Table 2</label><caption><p>Sensory panel demographics</p></caption>
  <table><tr><td>Panelists</td><td>12</td></tr></table>
</table-wrap>
<table-wrap><label>Table 3</label><caption><p>Odorant structures</p></caption>
  <graphic href="t3.png"/>
</table-wrap>
</body></article>"""


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    return tmp_path


def test_tables_keeps_cells_and_flags_odorant_tables():
    found = tables(JATS)

    assert [t.label for t in found] == ["Table 1", "Table 2"]  # Table 3 is only an image
    odorants, panel = found
    assert odorants.caption.startswith("Concentrations and odor activity values")
    assert odorants.footnotes == "Values are means of triplicates."
    assert "<td>12.5 ± 1.1</td>" in odorants.xml
    assert is_odorant_table(odorants)
    assert not is_odorant_table(panel)


def test_split_repeats_the_header_in_each_part():
    body = "".join(f"<tr><td>c{n}</td><td>{n}</td></tr>" for n in range(1, 21))
    table = Table(
        "Table 2",
        "Odorants",
        "",
        f"<table><thead><tr><th>Odorant</th></tr></thead><tbody>{body}</tbody></table>",
    )

    parts = split(table, 8)

    assert [p.part for p in parts] == ["rows 1-8 of 20", "rows 9-16 of 20", "rows 17-20 of 20"]
    assert all("<th>Odorant</th>" in p.xml for p in parts)
    assert "<td>c9</td>" in parts[1].xml and "<td>c8</td>" not in parts[1].xml
    assert split(table, 20) == [table]


def test_split_takes_the_first_row_as_header_without_a_thead():
    rows = "".join(f"<tr><td>r{n}</td></tr>" for n in range(4))
    parts = split(Table("Table 1", "", "", f"<table>{rows}</table>"), 2)

    assert [p.part for p in parts] == ["rows 1-2 of 3", "rows 3-3 of 3"]
    assert all("<td>r0</td>" in p.xml for p in parts)


PAPER = {"pmcid": "PMC1", "doi": "10.1/x", "food": "onion", "authors": "Doe J, Roe R",
         "title": "Key odorants of fried onion", "journal": "Food Chem", "year": "2020",
         "license": "cc by"}  # fmt: skip

ROWS = [
    # Two samples of fried onion in one study: the edge carries their median, in ppb.
    {"food": "Onion", "preparation": "fried", "compound": "dipropyl disulfide", "cid": "12377",
     "concentration": "10", "unit": "µg/kg", "odor_threshold": "3.2", "threshold_unit": "µg/L",
     "threshold_medium": "water"},
    {"food": "onion", "preparation": "fried", "compound": "dipropyl disulfide", "cid": "12377",
     "concentration": "0.03", "unit": "mg/kg", "odor_threshold": "0.01", "threshold_unit": "ng/L",
     "threshold_medium": "air"},
    {"food": "onion", "preparation": "Sautéed", "compound": "dipropyl disulfide", "cid": "12377",
     "concentration": "", "unit": "", "odor_threshold": "", "threshold_unit": "",
     "threshold_medium": ""},
    {"food": "onion", "preparation": "raw", "compound": "propanethial S-oxide", "cid": "",
     "concentration": "5", "unit": "µg/kg", "status": "unmatched"},
    {"food": "onion", "preparation": "raw", "compound": "hexanal", "cid": "6184",
     "concentration": "40", "unit": "µg/kg", "status": "reject"},
]  # fmt: skip


def write_reviewed(rows):
    path = studies.reviewed_csv()
    path.parent.mkdir(parents=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=match_step.FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({"status": "", "doi": "10.1/x", "pmcid": "PMC1", "table": "Table 1",
                             "sample": "s", "cas": "", "oav": "", "source_cell": "", **row})  # fmt: skip


def test_load_aggregates_samples_and_skips_rejected_and_unmatched_rows(data_dir):
    write_reviewed(ROWS)
    credit(PAPER)

    dataset = studies_source.load()

    [onion] = dataset.ingredients
    assert (onion.id, onion.name, onion.sources) == ("onion", "Onion", ["doi:10.1/x"])
    preps = {p.technique: p for p in onion.preparations}
    assert set(preps) == {"fried", "sauteed"}  # raw rows were unmatched or rejected
    [fried] = preps["fried"].contains
    assert (fried.cid, fried.source, fried.unit) == (12377, "doi:10.1/x", "ppb")
    assert fried.concentration == pytest.approx(20)  # median of 10 and 30 ppb
    [sauteed] = preps["sauteed"].contains
    assert sauteed.concentration is None  # detected, not quantified
    [compound] = dataset.compounds
    assert compound.odor_threshold_ppb == pytest.approx(3.2)  # the air threshold is ignored


def test_load_refuses_rows_from_an_uncredited_paper(data_dir):
    write_reviewed(ROWS)

    with pytest.raises(ValueError, match=r"uncredited papers \['PMC1'\]"):
        studies_source.load()


class FakeStream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


class FakeClient:
    """Answers each table with the next queued message, and records what it was asked."""

    def __init__(self, messages):
        self.messages_queue = list(messages)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self.stream))

    def stream(self, **request):
        self.requests.append(request)
        return FakeStream(self.messages_queue.pop(0))


def odorant_row(**overrides):
    row = {"food": "onion", "preparation": "fried", "sample": "fried 10 min",
           "compound": "dipropyl disulfide", "cas": "629-19-6", "concentration": 12.5,
           "unit": "µg/kg", "odor_threshold": None, "threshold_unit": None,
           "threshold_medium": None, "oav": None, "source_cell": "12.5 ± 1.1"}  # fmt: skip
    return OdorantRow(**{**row, **overrides})


def write_paper():
    studies.xml_dir().mkdir(parents=True)
    (studies.xml_dir() / "PMC1.xml").write_text(JATS, encoding="utf-8")
    with open(studies.papers_csv(), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=find_step.FIELDS)
        writer.writeheader()
        writer.writerow(PAPER)


def test_extract_sends_only_odorant_tables_and_writes_rows_once(data_dir):
    write_paper()
    rows = TableRows(rows=[odorant_row()])
    client = FakeClient([SimpleNamespace(stop_reason="end_turn", parsed_output=rows)])

    extract_step.extract(extractor=ClaudeExtractor(client=client))
    extract_step.extract(
        extractor=ClaudeExtractor(client=client)
    )  # rows file exists, so nothing is re-sent

    assert len(client.requests) == 1  # Table 2 isn't an odorant table
    assert "Table 1" in client.requests[0]["messages"][0]["content"]
    [line] = (studies.rows_dir() / "PMC1.jsonl").read_text(encoding="utf-8").splitlines()
    record = json.loads(line)
    assert (record["doi"], record["table"], record["model"], record["compound"]) == (
        "10.1/x",
        "Table 1",
        "claude-opus-5-5",
        "dipropyl disulfide",
    )
    [entry] = read_credits()
    assert entry == {
        "pmcid": "PMC1",
        "doi": "10.1/x",
        "authors": "Doe J, Roe R",
        "title": "Key odorants of fried onion",
        "journal": "Food Chem",
        "year": "2020",
        "license": "cc by",
        "url": "https://doi.org/10.1/x",
    }


def test_extract_credits_papers_extracted_on_an_earlier_run(data_dir):
    write_paper()
    studies.rows_dir().mkdir(parents=True)
    (studies.rows_dir() / "PMC1.jsonl").write_text('{"compound": "x"}\n', encoding="utf-8")
    client = FakeClient([])  # nothing to extract, so no request may be made

    extract_step.extract(extractor=ClaudeExtractor(client=client))

    assert [c["pmcid"] for c in read_credits()] == ["PMC1"]
    assert client.requests == []


def test_extract_skips_a_table_the_model_did_not_finish(data_dir):
    write_paper()
    client = FakeClient([SimpleNamespace(stop_reason="max_tokens", parsed_output=None)])

    extract_step.extract(extractor=ClaudeExtractor(client=client))

    assert (studies.rows_dir() / "PMC1.jsonl").read_text(encoding="utf-8") == ""
    assert read_credits() == []  # nothing derived, so nothing to credit


def fake_ollama(monkeypatch, body):
    """Answers Ollama chat requests with `body`, and records what was sent."""
    sent = []

    def post(url, json, **_):
        sent.append((url, json))
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(extract_step.httpx, "post", post)
    return sent


def test_ollama_extractor_holds_the_model_to_the_row_schema(data_dir, monkeypatch):
    write_paper()
    rows = TableRows(rows=[odorant_row()])
    content = rows.model_dump_json()
    sent = fake_ollama(monkeypatch, {"done_reason": "stop", "message": {"content": content}})

    extract_step.extract(extractor=OllamaExtractor(model="qwen3:8b", url="http://ollama:11434"))

    [(url, request)] = sent
    assert url == "http://ollama:11434/api/chat"
    assert request["model"] == "qwen3:8b"
    assert request["format"] == TableRows.model_json_schema()
    assert request["options"]["num_ctx"] == settings.ollama_num_ctx
    assert request["options"]["num_predict"] == settings.ollama_max_tokens
    [line] = (studies.rows_dir() / "PMC1.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(line)["model"] == "qwen3:8b"
    assert [c["pmcid"] for c in read_credits()] == ["PMC1"]


@pytest.mark.parametrize(
    "body",
    [
        {"done_reason": "length", "message": {"content": '{"rows": ['}},
        {"done_reason": "stop", "message": {"content": '{"rows": [{"food": "onion"}]}'}},
    ],
    ids=["ran out of context", "invalid rows"],
)
def test_ollama_extractor_skips_unusable_output(data_dir, monkeypatch, body):
    write_paper()
    fake_ollama(monkeypatch, body)

    extract_step.extract(extractor=OllamaExtractor(model="qwen3:8b"))

    assert (studies.rows_dir() / "PMC1.jsonl").read_text(encoding="utf-8") == ""
    assert read_credits() == []


def test_find_keeps_the_citation_from_a_core_search_result():
    result = {
        "pmcid": "PMC9",
        "doi": "10.9/y",
        "authorString": "Kilic-Buyukkurt O, Selli S.",
        "title": "Odorants of &lt;i&gt;Allium&lt;/i&gt; sativum.",
        "journalInfo": {"journal": {"title": "Heliyon"}},
        "pubYear": "2023",
        "license": "cc by-nc-nd",
    }

    assert find_step.paper(result, "garlic") == {
        "pmcid": "PMC9",
        "doi": "10.9/y",
        "food": "garlic",
        "authors": "Kilic-Buyukkurt O, Selli S",
        "title": "Odorants of Allium sativum",
        "journal": "Heliyon",
        "year": "2023",
        "license": "cc by-nc-nd",
    }


class FakeResolver:
    def __init__(self, cids):
        self.cids = cids

    def cid(self, row):
        return self.cids.get(row["compound"])

    def save(self):
        pass


def test_match_adds_new_rows_and_keeps_review_edits(data_dir):
    studies.rows_dir().mkdir(parents=True)
    first = odorant_row().model_dump()
    second = odorant_row(compound="propanethial S-oxide", cas=None).model_dump()
    jsonl = studies.rows_dir() / "PMC1.jsonl"
    record = {"doi": "10.1/x", "pmcid": "PMC1", "table": "Table 1"}
    jsonl.write_text(json.dumps({**record, **first}) + "\n", encoding="utf-8")

    match_step.match(FakeResolver({"dipropyl disulfide": 12377}))
    [row] = match_step.read_reviewed()
    assert (row["cid"], row["status"]) == ("12377", "")

    # A reviewer rejects the row, then a re-run adds a newly extracted one.
    row["status"] = "reject"
    with open(studies.reviewed_csv(), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=match_step.FIELDS)
        writer.writeheader()
        writer.writerow(row)
    jsonl.write_text(
        json.dumps({**record, **first}) + "\n" + json.dumps({**record, **second}) + "\n",
        encoding="utf-8",
    )
    match_step.match(FakeResolver({"dipropyl disulfide": 12377}))

    rows = match_step.read_reviewed()
    assert [(r["compound"], r["status"], r["cid"]) for r in rows] == [
        ("dipropyl disulfide", "reject", "12377"),
        ("propanethial S-oxide", "unmatched", ""),
    ]
