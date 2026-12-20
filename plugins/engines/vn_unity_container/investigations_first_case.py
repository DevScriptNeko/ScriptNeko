# SPDX-License-Identifier: GPL-3.0-only
"""Exact additional English first-case messages and native gallery closure."""
from .freeze import configuration
from .investigations_cached_assets import InvestigationsCachedAllAssets
from .investigations_compact_text import InvestigationsCompactText
from .investigations_metadata import load
from .investigations_qualified_text import InvestigationsQualifiedText
from .investigations_rgba_image import fail

VARIANT = "investigations-unity2022-english-first-case-all-graphics-catalog-v1"


class FirstCaseNativeText(InvestigationsQualifiedText):
    def __init__(self):
        facts = load("investigations_first_case_facts.json")
        self._extra_widths = {int(opcode, 16): size for opcode, size in facts["gk2_extra_widths"].items()}

    def command_widths(self, game):
        widths = super().command_widths(game)
        if game == "gk2":
            return widths | self._extra_widths
        return widths


class FirstCaseCompactText(InvestigationsCompactText):
    format_id = "vn_unity_container:investigations-first-case-text"

    def __init__(self):
        self.inner = FirstCaseNativeText()


class InvestigationsFirstCase(InvestigationsCachedAllAssets):
    codec_id = "vn_unity_container:investigations-first-case-all-assets"
    expected_groups = 80
    expected_files = 85

    @classmethod
    def load_scope(cls):
        current = super().load_scope()
        facts = load("investigations_first_case_facts.json")["games"]
        extra = [
            {"kind": "bundle", "name": entry["name"], "files": [entry["name"]],
             "images": entry["documents"], "payload": game}
            for game, entry in facts.items()
        ]
        return {**current, "groups": [*current["groups"], *extra]}

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        facts = load("investigations_first_case_facts.json")["games"]
        for game, child in zip(facts, self.children[-len(facts):], strict=True):
            if child.game != game:
                fail("config", "First-case metadata is out of order")
            child.format = FirstCaseNativeText()
            child.empty = facts[game]["opaque"]

    @staticmethod
    def validate_config(config):
        if dict(configuration(config)) != {"variant": VARIANT}:
            fail("config", "Select the exact English first-case and native graphics closure")
