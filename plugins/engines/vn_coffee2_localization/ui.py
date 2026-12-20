"""Explicit I2-style UI CSV field projection. SPDX-License-Identifier: GPL-3.0-only

Record lines are restricted to LF. Other UI CSV variants fail closed pending
qualification. This component is not attached to a game profile.
"""
from .dialogue import CoffeeDialogueCsv

VARIANT='coffee2-ui-english-to-polish-lf-v1'
HEADERS=('Key','Type','Desc','English','Indonesian','Japanese','Chinese','Korean','Russian',
         'TraditionalChinese [zh-TW]','German','French','Spanish','Brazil','Turkish','Polish')

class CoffeeUICsv(CoffeeDialogueCsv):
    format_id='vn_coffee2_localization:ui-english-to-polish'
    variant=VARIANT
    headers=HEADERS
    source_index=3
    target_index=15
    normalize_quoted_lf=False
    allow_record_crlf=False
    has_spoken_keys = False
