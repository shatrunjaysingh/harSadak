"""Who may see what: state → district → zone.

An officer's `jurisdiction_path` is "JH" (whole state), "JH/RNC" (a district) or
"JH/RNC/Z1" (a zone). A case is visible when its path is the officer's path or lies
under it. Every query that returns cases, evidence, challans or figures goes through
`visible()`. A case outside the officer's area is reported as not found, so its
existence is not revealed either.
"""

from __future__ import annotations

import re

from sqlalchemy import or_
from sqlalchemy.sql.elements import ColumnElement

_PATH = re.compile(r"^[A-Z0-9-]{1,12}(/[A-Z0-9-]{1,12}){0,2}$")


def valid_path(path: str) -> bool:
    return bool(_PATH.match(path))


def covers(officer_path: str, path: str) -> bool:
    return path == officer_path or path.startswith(officer_path + "/")


def visible(column: ColumnElement[str], officer_path: str, narrow_to: str | None = None) -> ColumnElement[bool]:
    """SQL condition: rows under the officer's area, optionally narrowed to a sub-area.

    A `narrow_to` outside the officer's own area is ignored (it can only narrow)."""
    if not valid_path(officer_path):
        raise ValueError("Bad jurisdiction path")  # never build SQL from an unchecked path
    path = narrow_to if narrow_to and valid_path(narrow_to) and covers(officer_path, narrow_to) else officer_path
    return or_(column == path, column.like(path + "/%"))
