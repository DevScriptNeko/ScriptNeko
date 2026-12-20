# SPDX-License-Identifier: GPL-3.0-only
"""Name-entry prose only; native keyboard character grids remain immutable.

The reviewed 106-entry table uses entries 0..5 as prompts and 6..105 as
input alphabets/candidate grids. Grid positions determine inserted glyphs;
they are functional data, not independent translation strings.
"""
from collections.abc import Mapping
from dataclasses import replace
from scriptneko.sdk import Document
from .ui_dialogue import HeseUiTables, fail

FORMAT = 'vn_hunex_pc:hese-name-entry-labels'
VARIANT = 'hese-pc-native-name-entry-six-labels-v1'


class HeseNameEntryLabels(HeseUiTables):
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the reviewed native name-entry labels')

    def parse(self, raw, config):
        full = super().parse(raw, config)
        if len(full.state.entries) != 106:
            fail('variant', 'Expected the reviewed 106-entry name-input table')
        kept_keys = {key for entry in full.state.entries[:6]
                     for key, _, _ in entry.spans}
        units = tuple(replace(unit, order=order) for order, unit in enumerate(
            unit for unit in full.units if unit.key in kept_keys))
        entries = tuple(entry if entry.ordinal < 6 else replace(entry, spans=())
                        for entry in full.state.entries)
        return Document(FORMAT, raw, units, replace(full.state, entries=entries))
