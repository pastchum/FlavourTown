from __future__ import annotations

from typing import Any, Optional

import neo4j
from neo4j import Driver, GraphDatabase

from .config import settings

_driver: Optional[Driver] = None

# Optional properties (concentration, odour threshold) are often absent graph-wide; don't warn
# that their keys "do not exist" on every query that reads them. Driver 6 renamed the option.
_QUIET = {
    "notifications_disabled_classifications"
    if int(neo4j.__version__.split(".")[0]) >= 6
    else "notifications_disabled_categories": ["UNRECOGNIZED"]
}


def get_driver() -> Driver:
    global _driver
    if _driver is None:
        _driver = GraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
            **_QUIET,
        )
    return _driver


def close_driver() -> None:
    global _driver
    if _driver is not None:
        _driver.close()
        _driver = None


def read(query: str, **params: Any) -> list[dict[str, Any]]:
    records, _, _ = get_driver().execute_query(query, params, routing_="r")
    return [r.data() for r in records]


def write(query: str, **params: Any) -> None:
    get_driver().execute_query(query, params)


def write_all(statements: list[tuple[str, dict[str, Any]]]) -> None:
    """Run several write statements in one transaction: readers see all of them or none."""

    def work(tx: Any) -> None:
        for query, params in statements:
            tx.run(query, params).consume()

    with get_driver().session() as session:
        session.execute_write(work)
