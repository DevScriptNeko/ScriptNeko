# SPDX-License-Identifier: GPL-3.0-only
"""Exact English labels forwarded to the stock border draw helper."""

from .birth_archive import BirthExtraDisplayArchive


class BirthBorderLabelsArchive(BirthExtraDisplayArchive):
    codec_id = 'vn_gamemaker_txtr:form-birth-vngen-border-labels'
    native_variant = 'form-gamemaker17-birth-vngen-border-labels-fixed-v1'
    _draw_strings = tuple(sorted((*BirthExtraDisplayArchive._draw_strings, *(277, 1404, 1405, 1406, 1407, 1417, 1418, 8316, 10773, 11841))))
