import pytest

from flavour_graph.ingest import run
from flavour_graph.ingest.models import (
    ContainsRecord,
    Dataset,
    IngredientRecord,
    PreparationRecord,
)
from flavour_graph.ingest.normalize import Alias, load_aliases, merge
from flavour_graph.ingest.sources.studies import named_only_by_studies


def ingredient(name, source, technique="raw", cid=1, id=None):
    return IngredientRecord(
        id=id or name.lower().replace(" ", "-"),
        name=name,
        sources=[source],
        preparations=[
            PreparationRecord(technique=technique, contains=[ContainsRecord(cid, source)])
        ],
    )


def ids(dataset):
    return {i.id: sorted(p.technique for p in i.preparations) for i in dataset.ingredients}


def test_a_synonym_merges_onto_its_ingredient_and_stays_searchable():
    aliases = {("allium sativum", ""): Alias("garlic")}
    dataset = merge(
        [
            Dataset(ingredients=[ingredient("Garlic", "flavordb")]),
            Dataset(ingredients=[ingredient("Allium sativum", "doi:10.1/x", cid=2)]),
        ],
        aliases,
    )

    [garlic] = dataset.ingredients
    assert (garlic.id, garlic.name) == ("garlic", "Garlic")
    assert garlic.aliases == ["allium sativum"]
    assert garlic.sources == ["doi:10.1/x", "flavordb"]
    [raw] = garlic.preparations
    assert [c.cid for c in raw.contains] == [1, 2]


def test_a_scoped_alias_corrects_only_its_own_source():
    aliases = {("bread", "doi:10.1/x"): Alias("black-garlic-bread", name="Black garlic bread")}
    dataset = merge(
        [
            Dataset(ingredients=[ingredient("Bread", "flavordb")]),
            Dataset(ingredients=[ingredient("Bread", "doi:10.1/x", cid=2)]),
            Dataset(ingredients=[ingredient("Bread", "doi:10.2/y", cid=3)]),
        ],
        aliases,
    )

    by_id = {i.id: i for i in dataset.ingredients}
    assert set(by_id) == {"bread", "black-garlic-bread"}
    assert by_id["black-garlic-bread"].name == "Black garlic bread"
    assert by_id["black-garlic-bread"].aliases == []  # a correction, not a synonym
    assert by_id["bread"].sources == ["doi:10.2/y", "flavordb"]


def test_an_alias_technique_replaces_raw_but_not_a_stated_technique():
    aliases = {("black garlic", ""): Alias("garlic", technique="aged")}
    dataset = merge(
        [
            Dataset(ingredients=[ingredient("Black garlic", "doi:10.1/x")]),
            Dataset(ingredients=[ingredient("Black garlic", "doi:10.2/y", technique="fried")]),
        ],
        aliases,
    )

    assert ids(dataset) == {"garlic": ["aged", "fried"]}


def test_technique_spellings_merge():
    dataset = merge(
        [
            Dataset(ingredients=[ingredient("Onion", "doi:10.1/x", technique="dry")]),
            Dataset(ingredients=[ingredient("Onion", "doi:10.2/y", technique="Dried")]),
        ],
        {},
    )

    assert ids(dataset) == {"onion": ["dried"]}


def test_load_aliases_reads_scope_name_and_technique(tmp_path):
    path = tmp_path / "aliases.csv"
    path.write_text(
        "alias,ingredient_id,name,technique,source,note\n"
        "Black  Garlic,garlic,,Caramelized,,aged\n"
        "bread,black-garlic-bread,Black garlic bread,,doi:10.1/x,its own food\n"
        ",ignored,,,,blank rows are skipped\n",
        encoding="utf-8",
    )

    assert load_aliases(path) == {
        ("black garlic", ""): Alias("garlic", technique="caramelised"),
        ("bread", "doi:10.1/x"): Alias("black-garlic-bread", name="Black garlic bread"),
    }


def test_report_lists_study_foods_that_no_curated_source_or_alias_vouches_for():
    aliases = {("bread", "doi:10.1/x"): Alias("black-garlic-bread")}
    dataset = merge(
        [
            Dataset(ingredients=[ingredient("Garlic", "flavordb")]),
            Dataset(
                ingredients=[
                    ingredient("Garlic", "doi:10.1/x"),
                    ingredient("Bread", "doi:10.1/x"),
                    ingredient("Ramsons", "doi:10.1/x"),
                ]
            ),
        ],
        aliases,
    )

    assert [i.id for i in named_only_by_studies(dataset, aliases)] == ["ramsons"]


class Recorder:
    """Stands in for the database side of an ingest, and records the order of calls."""

    def __init__(self, monkeypatch, fail_source=False):
        self.calls = []

        def source_load():
            self.calls.append("source")
            if fail_source:
                raise RuntimeError("source failed")
            return Dataset(ingredients=[ingredient("Garlic", "flavordb")])

        fake_source = type("Source", (), {"load": staticmethod(source_load)})
        monkeypatch.setitem(run.SOURCES, "fake", fake_source)
        monkeypatch.setattr(run.normalize, "load_aliases", dict)
        monkeypatch.setattr(run.loader, "clear", lambda: self.calls.append("clear"))
        monkeypatch.setattr(run.loader, "load", lambda dataset: self.calls.append("load"))
        monkeypatch.setattr(run.schema, "apply_schema", lambda: self.calls.append("schema"))
        monkeypatch.setattr(run.similarity_job, "run", lambda: 0)
        monkeypatch.setattr(run.db, "close_driver", lambda: None)


def test_rebuild_clears_the_graph_only_after_every_source_has_loaded(monkeypatch):
    recorder = Recorder(monkeypatch)

    run.main(["fake", "--rebuild"])

    assert recorder.calls == ["source", "clear", "schema", "load"]


def test_a_failing_source_leaves_the_graph_untouched(monkeypatch):
    recorder = Recorder(monkeypatch, fail_source=True)

    with pytest.raises(RuntimeError):
        run.main(["fake", "--rebuild"])

    assert recorder.calls == ["source"]


def test_without_rebuild_the_graph_is_not_cleared(monkeypatch):
    recorder = Recorder(monkeypatch)

    run.main(["fake"])

    assert "clear" not in recorder.calls
