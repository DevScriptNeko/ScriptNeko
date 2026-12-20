# SPDX-License-Identifier: GPL-3.0-only
"""The five US bin text libraries and the isolated twilight text subpackage.

Keep original byte budgets, offset arrays, control tokens, and every blank slot.
The twilight variant requires only the final 60-byte PAK, not its graphics.
"""
from plugins.vn_agar.dr_tables import BinText, TOKENS

VARIANT = 'dr2-steam-1312489-bin-text'
SIZES = {
    'help': (50856,(21,210,21)),
    'pb': (42376,(48,75,22,351,128,32,32)),
    'progress': (194128,(8,33,140,140,200,200,200,200,48,75,43,43,22,351,32,16,128,88,64,278,61,32,32,32,64,8)),
    'special': (27468,(64,233,36,86,43)),
    'sv': (17540,(71,65,65,65,65)),
    'twilight': (60,(2,)),
}


def config(table):
    return {'variant':VARIANT,'table':table}


class ExtraText(BinText):
    format_id = 'vn_agar_dr2:extra-text'
    variant = VARIANT
    sizes = SIZES
