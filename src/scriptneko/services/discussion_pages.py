"""Shared bounded page selection for discussions; no storage or transport dependency."""

import re
from .edits import EditError


def integer(value, name, minimum=0, maximum=(1 << 63) - 1):
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[0-9]{1,19}", value)
        or not minimum <= int(value) <= maximum
    ):
        raise EditError("invalid", f"Invalid {name}")
    return int(value)


def page_query(values):
    if not isinstance(values, dict) or set(values) - {"limit", "offset", "around"}:
        raise EditError("invalid", "Unknown discussion query fields")
    limit = integer(values.get("limit", "50"), "limit", 1, 100)
    offset = values.get("offset", "last")
    if offset != "last":
        offset = integer(offset, "offset")
    around = None
    if "around" in values:
        if "offset" in values:
            raise EditError("invalid", "around excludes offset")
        around = integer(values["around"], "around", 1)
    return {"limit": limit, "offset": offset, "around": around}
