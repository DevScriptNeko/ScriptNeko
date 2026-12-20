# SPDX-License-Identifier: GPL-3.0-only
from collections.abc import Mapping

from scriptneko.sdk import Document

from . import scenario_sc3 as scenario
from . import startup_sc3 as startup
from .selector_roster import ADMITTED


class Ever17SupplementalSc3(startup.Ever17StartupSc3):
    def validate_config(self, config):
        if config != scenario.CONFIG:
            super().validate_config(config)

    def parse(self, raw, config):
        self.validate_config(config)
        if config == scenario.CONFIG:
            script, units = scenario.project(raw, ADMITTED, self.checkpoint)
            return Document(startup.FORMAT, raw, units, script.digest)
        return super().parse(raw, config)

    def render(self, document, translations, config):
        self.validate_config(config)
        if not isinstance(translations, Mapping):
            startup.fail('invalid_translation_map')
        if config == scenario.CONFIG:
            return scenario.render(document, translations, ADMITTED, self.checkpoint)
        return super().render(document, translations, config)


def setup(context):
    context.register_format(Ever17SupplementalSc3())
