# SPDX-License-Identifier: GPL-3.0-only
"""Editable UI text backed by exact English PsyncA label consumers."""

from dataclasses import replace
from hashlib import sha256
import json

from scriptneko.sdk import FormatError, Unit

from .binary import read_map
from .english_ui_text_authority import LAYOUTS, SOURCE_AUTHORITY_SHA256
from .nosleep_controlled import NativeMap, NoSleepControlledMap, NoSleepControlledText
from .paired_english_actors import ExactEnglishActors
from .somnium2_literal_map import State
from .text_controls import literal


AUTHORITY_SHA256 = "027b62af42f7b26e800403134c5a7d06b7976d78ef8bfc88e846dfb33b4846bc"
FORMAT = "vn_nosleep_msgpack:controlled-linked-english-ui"
PACKAGE = "vn_nosleep_msgpack:controlled-native-paired-english-ui"
CONFIG = {"variant": "nosleep-v47-exact-english-ui-and-actors-v1"}


def pin(raw):
    return sha256(raw).hexdigest()


def authority():
    value = {"layouts": LAYOUTS, "source_authority_sha256": SOURCE_AUTHORITY_SHA256}
    raw = (json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    if pin(raw) != AUTHORITY_SHA256:
        raise FormatError("variant", "No Sleep English UI message authority differs")
    return {key: tuple(keys) for key, keys in LAYOUTS.items()}


class EnglishUiMap(NoSleepControlledMap):
    def __init__(self):
        self.allowed = authority()

    def parse(self, raw, config):
        baseline = super().parse(raw, config)
        rows = read_map(baseline.state.inner)
        layout = pin(json.dumps([key for key, *_ in rows], separators=(",", ":"), ensure_ascii=False).encode())
        if layout not in self.allowed:
            raise FormatError("variant", "No Sleep English UI map has an unqualified key layout")
        allowed = set(self.allowed[layout])
        labels = {key: text for key, text, _, _ in rows if key in allowed}
        if labels.keys() != allowed or any(not literal(text) for text in labels.values()):
            raise FormatError("variant", "No Sleep English UI fields do not match their source layout")
        units, entries = list(baseline.units), list(baseline.state.entries)
        for key, text in labels.items():
            identity = "entry-" + pin(key.encode("ascii"))
            units.append(Unit(identity, text, order=len(units)))
            entries.append((identity, key))
        return replace(baseline, units=tuple(units), state=State(baseline.state.inner, tuple(entries)))


class EnglishUiLinkedText(NoSleepControlledText):
    format_id = FORMAT

    def __init__(self):
        self.base = NativeMap()
        self.base.map = EnglishUiMap()

    @staticmethod
    def validate_config(config):
        if dict(config) != CONFIG:
            raise FormatError("config", "Select the exact English No Sleep UI and actor text profile")


class EnglishUiPackage(ExactEnglishActors):
    codec_id = PACKAGE
    text_config = CONFIG

    def __init__(self, check=lambda: None):
        super().__init__(check)
        self.format = EnglishUiLinkedText()
