# SPDX-License-Identifier: GPL-3.0-only
"""Exact loose ZTD carrier and bounded authored opening windows."""
import json
from pathlib import Path
from struct import Struct

PROFILE = ('profile_zero_time_dilemma:windows-311240-en-prepared-openings', '1.3.0')
DEFAULT = ('profile_zero_time_dilemma:windows-311240-en-ui-v2', '1.1.0')
PARENT = ('profile_zero_time_dilemma:windows-311240-en-extended-wrapper-actors', '1.2.0')
PREFIX = 'scriptneko-ztd-opening'
MAX_DONOR = 16 * 1024**2
FIRST, STOP = 961, 1054
RESTART = 1016
EDIT = range(0, 9)
BOX = (76, 418, 200, 62)
DIM = (1280, 720)
RATE = (2997, 100)
IVF = Struct('<4sHH4sHHIIII')
PACKET = Struct('<IQ')
CATALOGUE = Path(__file__).with_name('ztd_opening_slots.json')
SLOTS = {locale: f'data/root/movie/op_{locale}.webm' for locale in ('en','jp')}
UPLOADS = {f'{PREFIX}/{locale}-1016-1054.ivf': locale for locale in SLOTS}


def catalogue():
    return json.loads(CATALOGUE.read_bytes())
