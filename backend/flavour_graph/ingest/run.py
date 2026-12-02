"""Entry point: python -m flavour_graph.ingest.run [--rebuild] [source ...]"""

from __future__ import annotations

import argparse
import sys
from typing import Optional

from .. import db, schema
from ..similarity import job as similarity_job
from . import load as loader
from . import normalize
from .sources import flavordb, sample, studies

SOURCES = {"sample": sample, "flavordb": flavordb, "studies": studies}


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m flavour_graph.ingest.run")
    parser.add_argument("sources", nargs="*", default=["sample"], help=f"from {sorted(SOURCES)}")
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="delete the graph before loading, so data a source dropped or an alias moved is gone",
    )
    args = parser.parse_args(argv)
    unknown = [n for n in args.sources if n not in SOURCES]
    if unknown:
        sys.exit(f"Unknown source(s): {unknown}. Available: {sorted(SOURCES)}")

    # Read and merge every source before touching the graph, so a failing source can't leave
    # a rebuild half done.
    aliases = normalize.load_aliases()
    dataset = normalize.merge([SOURCES[n].load() for n in args.sources], aliases)
    unvouched = studies.named_only_by_studies(dataset, aliases)
    if unvouched:
        names = ", ".join(sorted(i.id for i in unvouched))
        print(
            f"{len(unvouched)} ingredients are named only by studies: {names}. "
            "If any means an existing food, add it to data/aliases.csv."
        )

    if args.rebuild:
        loader.clear()
    schema.apply_schema()
    loader.load(dataset)
    print(f"Loaded {len(dataset.ingredients)} ingredients, {len(dataset.compounds)} compounds")

    written = similarity_job.run()
    print(f"Wrote {written} SIMILAR_TO edges")
    db.close_driver()


if __name__ == "__main__":
    main()
