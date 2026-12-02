import httpx
import pytest

from flavour_graph.config import settings
from flavour_graph.ingest.models import DEFAULT_TECHNIQUE
from flavour_graph.ingest.sources import flavordb

# Rows in the snapshot's own shape, including its leftover index columns and odd cells.
ENTITIES = """\
,Unnamed: 0.1,Unnamed: 0,entity id,alias,synonyms,scientific name,category,molecules
0,0.0,0.0,1,black pepper,"{'black pepper', ' Pepper '}",piper,spice,"{8094, 31252}"
1,1.0,1.0,2,Baking soda,,,,{8094}
"""

MOLECULES = """\
,Unnamed: 0,pubchem id,common name,flavor profile
0,0.0,8094,Hexanal,"{'grassy', 'green'}"
1,1.0,31252,Piperine,odorless
"""


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    flavordb.raw_dir().mkdir(parents=True)
    (flavordb.raw_dir() / "flavor_db.csv").write_text(ENTITIES)
    (flavordb.raw_dir() / "molecules.csv").write_text(MOLECULES)


def test_load_parses_entities_into_raw_preparations(snapshot):
    dataset = flavordb.load()

    pepper, soda = dataset.ingredients
    assert (pepper.id, pepper.name, pepper.category) == ("black-pepper", "Black pepper", "spice")
    assert pepper.aliases == ["pepper"]
    [prep] = pepper.preparations
    assert prep.technique == DEFAULT_TECHNIQUE
    assert [(c.cid, c.source, c.concentration) for c in prep.contains] == [
        (8094, "flavordb", None),
        (31252, "flavordb", None),
    ]
    assert (soda.id, soda.name, soda.category, soda.aliases) == (
        "baking-soda",
        "Baking soda",
        None,
        [],
    )


def test_load_parses_compounds_and_bare_flavour_profiles(snapshot):
    compounds = {c.cid: c for c in flavordb.load().compounds}

    assert compounds[8094].name == "Hexanal"
    assert compounds[8094].descriptors == ["grassy", "green"]
    assert compounds[31252].descriptors == ["odorless"]


def test_fetch_rejects_files_that_fail_the_checksum(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(
        httpx,
        "get",
        lambda url, **_: httpx.Response(
            200, content=b"tampered", request=httpx.Request("GET", url)
        ),
    )
    with pytest.raises(RuntimeError, match="expected sha256"):
        flavordb.fetch()
    assert not any(flavordb.raw_dir().iterdir())
