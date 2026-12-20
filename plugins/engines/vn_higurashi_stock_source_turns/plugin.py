# SPDX-License-Identifier: GPL-3.0-only

from . import chapter05
from . import chapter06
from . import chapter07
from . import chapter08
from .provider import StockAuthoredTurns


TABLES = {
    '577480': chapter05.CARRIERS,
    '668350': chapter06.CARRIERS,
    '1034940': chapter07.CARRIERS,
    '1243670': chapter08.CARRIERS,
}


def setup(context):
    witnesses = {(app, member): row for app, table in TABLES.items() for member, row in table.items()}
    context.register_format(StockAuthoredTurns(witnesses))
