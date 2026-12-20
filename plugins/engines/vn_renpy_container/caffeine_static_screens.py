# SPDX-License-Identifier: GPL-3.0-only
"""Keep Caffeine's two verified compiled screens behind a distinct format identity."""
from scriptneko.sdk import FormatError

from .compiled_ui import CompiledDisplayText, ui_configuration

VARIANT = 'rpyc-7.3.4.596-unlocked-literals-menu-selfref-v2'


class CaffeineStaticScreens(CompiledDisplayText):
    format_id = 'vn_renpy_container:caffeine-static-screens'

    def validate_config(self, config):
        dialect, projection, *_ = ui_configuration(config)
        if len(config) != 2 or dialect['variant'] != VARIANT or projection != 'ui-only':
            raise FormatError('config', 'Use the exact Caffeine static-screen dialect and UI-only projection')

    def parse(self, raw, config):
        document = super().parse(raw, config)
        spans = document.state.spans
        if (len(spans) not in (1, 241) or len(document.units) != len(spans)
                or any(span.role != 'display' or span.program[span.begin:span.begin + 1] not in ('"', "'")
                       for span in spans)):
            raise FormatError('variant', 'Expected the exact Caffeine static-screen field layout')
        return document
