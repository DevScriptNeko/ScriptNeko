"""One source-backed plain Hazy rights heading beside the story projection.

SPDX-License-Identifier: GPL-3.0-only
"""

from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
import re

from scriptneko.sdk import ArchiveMember, Document, FormatError, GameAssetError, Unit

from .mermaid_menu_title import validate_text
from .mermaid_package import LANGUAGES, LOCALE, MermaidClearDialoguePackage
from .simple_textasset import decode, encode

KEY = "title_rights_notation"
KIND = "rights-title"
VARIANT = "mermaid-hazy-rights-title-v1"
FIELD = re.compile(rf"(?m)^{KEY},([^\r\n]+)(?=\r?$)")


class MermaidRightsTitleText:
    api_version = 1
    format_id = "vn_unity_container:mermaid-hazy-rights-title-text"
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            raise FormatError("config", "Select the exact Mermaid Hazy rights heading")

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= 4096:
            raise FormatError("literal", "Invalid Mermaid Hazy rights heading")
        try:
            title = raw.decode("utf-8")
        except UnicodeError as error:
            raise FormatError("literal", "Mermaid Hazy rights heading requires valid UTF-8") from error
        validate_text(title)
        return Document(self.format_id, raw, (Unit(KEY, title),), None)

    def render(self, document, replacements, config):
        if document != self.parse(document.raw, config) or document.state is not None:
            raise FormatError("snapshot", "Expected the original Mermaid Hazy rights heading")
        if not isinstance(replacements, Mapping) or set(replacements) - {KEY}:
            raise FormatError("unknown_key", "Unknown Mermaid Hazy rights heading key")
        return validate_text(replacements[KEY]) if KEY in replacements else document.raw


@dataclass(frozen=True)
class Heading:
    archive_key: str
    asset: bytes
    start: int
    end: int
    text: bytes


class MermaidRightsDialoguePackage(MermaidClearDialoguePackage):
    codec_id = "vn_unity_container:mermaid-hazy-linked-text-rights"
    title_format = MermaidRightsTitleText()

    def extra_projection(self, localizations, config):
        name = "Hazy_Localization_" + LANGUAGES[config["language"]]
        archive_key, raw, text = localizations[name]
        matches = list(FIELD.finditer(text))
        if len(matches) != 1:
            raise GameAssetError("metadata", "The supported Hazy rights heading is missing or ambiguous")
        heading = matches[0]
        try:
            value = validate_text(heading[1])
        except FormatError as error:
            raise GameAssetError("metadata", "The supported Hazy rights heading is not plain text") from error
        start, end = heading.span(1)
        state = Heading(archive_key, raw, start, end, value)
        return ((ArchiveMember(KIND, name + ".rights-title", len(value)),), {KIND: value}, state)

    def additional_changes(self, fresh, replacements, changes):
        if KIND not in replacements:
            return
        state = fresh.state.extra_state
        replacement = self.read_replacement(replacements[KIND], minimum=1, maximum=4096)
        try:
            document = self.title_format.parse(replacement, {"variant": VARIANT})
        except FormatError as error:
            raise GameAssetError("metadata", "The changed Hazy rights heading must be plain text") from error
        if replacement != state.text:
            original = decode(state.asset)
            value = document.units[0].source
            changed = original.text[:state.start] + value + original.text[state.end:]
            if state.archive_key in changes:
                raise GameAssetError("metadata", "The Hazy story and rights heading must use separate TextAssets")
            changes[state.archive_key] = BytesIO(encode(original, changed))
