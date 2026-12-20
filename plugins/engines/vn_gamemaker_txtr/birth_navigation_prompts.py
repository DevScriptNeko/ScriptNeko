# SPDX-License-Identifier: GPL-3.0-only
"""Exact navigation prompts drawn by the stock transformed helpers."""

from .birth_border_labels import BirthBorderLabelsArchive


class BirthNavigationPrompts(BirthBorderLabelsArchive):
    codec_id = 'vn_gamemaker_txtr:form-birth-vngen-navigation-prompts'
    native_variant = 'form-gamemaker17-birth-vngen-navigation-prompts-fixed-v1'
    _draw_strings = tuple(sorted((*BirthBorderLabelsArchive._draw_strings, *(1183, 3707))))
