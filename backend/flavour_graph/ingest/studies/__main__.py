"""python -m flavour_graph.ingest.studies {find,fetch,extract,match}"""

from __future__ import annotations

import argparse

from .extract import extract
from .fetch import fetch
from .find import find
from .match import match


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m flavour_graph.ingest.studies")
    steps = parser.add_subparsers(dest="step", required=True)
    find_args = steps.add_parser("find", help="search Europe PMC for papers on each food")
    find_args.add_argument("foods", nargs="+")
    find_args.add_argument("--limit", type=int, default=25, help="papers per food")
    steps.add_parser("fetch", help="download full text for listed papers")
    extract_args = steps.add_parser("extract", help="extract odorant rows with a model")
    extract_args.add_argument("--limit", type=int, help="papers to extract this run")
    extract_args.add_argument(
        "--backend",
        choices=["claude", "ollama"],
        default="claude",
        help="Claude through the Anthropic API, or a local model through Ollama",
    )
    extract_args.add_argument("--model", help="model name; defaults to each backend's own")
    steps.add_parser("match", help="resolve compounds to PubChem CIDs")
    args = parser.parse_args()

    if args.step == "find":
        find(args.foods, args.limit)
    elif args.step == "fetch":
        fetch()
    elif args.step == "extract":
        extract(args.limit, backend=args.backend, model=args.model)
    else:
        match()


if __name__ == "__main__":
    main()
