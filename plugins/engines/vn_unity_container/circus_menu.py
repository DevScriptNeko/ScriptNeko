# SPDX-License-Identifier: GPL-3.0-only
"""Bounded Circus authored menu captions and choice labels."""

from dataclasses import dataclass

from . import circus_text as circus
from .circus_native import Asset, CircusOutputArchive
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, Unit


SLOT_NAMES = {0x40067: 'menu-hover', 0x4006b: 'menu-hit', 0x4006e: 'menu-normal', 0x4009e: 'choice'}
MARKERS = ((3, 0), (3, 0), (3, 0), (3, 1))


@dataclass(frozen=True)
class DisplaySlot:
    call: int
    family: str
    argument_offset: int
    string_index: int
    text: str


def captions(script):
    for ordinal, (op, value) in enumerate(script.commands):
        if op != 4 or value not in SLOT_NAMES:
            continue
        start = ordinal - 8
        operands = script.commands[start:ordinal:2]
        if (start < 0 or any(kind != 0 for kind, _ in operands)
                or script.commands[start + 1:ordinal:2] != MARKERS):
            raise FormatError('layout', 'Circus menu caption call did not match its exact typed operands')
        text_index = operands[3][1]
        if text_index >= len(script.strings):
            raise FormatError('layout', 'Circus menu caption index exceeded its string table')
        yield DisplaySlot(ordinal, SLOT_NAMES[value], ordinal - 2, text_index, script.strings[text_index])


class CircusMenuCodec(circus.CircusOutputMessageCodec):
    """Both call families write their last textual operand at ordinal minus two."""
    format_id = 'vn_unity_container:circus-scr-output-and-menu-en'
    variant = 'circus-scr-1-output-and-menu-calls-v1'

    def parse(self, raw, config):
        self.validate_config(config)
        parsed = circus.parse_payload(circus.textasset(raw).payload)
        native_messages = list(circus.messages(parsed, additional_output=True))
        fields = [(ordinal, f'call-{ordinal:06d}', text, speaker) for ordinal, speaker, text in native_messages]
        fields.extend((slot.call, f'menu-{slot.call:06d}', slot.text, None) for slot in captions(parsed) if slot.text.strip())
        units = tuple(Unit(key, text, speaker=speaker, order=index)
            for index, (_, key, text, speaker) in enumerate(sorted(fields)))
        return Document(self.format_id, raw, units, None)

class CircusMenuArchive(CircusOutputArchive):
    codec_id = 'vn_unity_container:circus-output-and-menu'
    variant = 'circus-unity55-output-and-menu-v1'
    dialogue_codec = CircusMenuCodec

    def inspect(self, source, config):
        index = super().inspect(source, config)
        if index.state.projection != 'dialogue':
            return index
        node = self.node(source, index.state.outer)
        included = {member.key for member in index.members}
        assets = list(index.members)
        for member in index.state.inner.members:
            if member.state.class_id != 49 or member.key in included:
                continue
            start = index.state.inner.state.data_offset + member.state.relative_offset
            raw = self.inner.read(node, start, member.size)
            payload = circus.textasset(raw).payload
            if not payload.startswith(circus.SIGNATURE):
                continue
            script = circus.parse_payload(payload)
            if any(slot.text.strip() for slot in captions(script)):
                assets.append(ArchiveMember(member.key, member.name, member.size, Asset(start, None)))
        return ArchiveIndex(self.codec_id, tuple(sorted(assets, key=lambda member: member.key)), index.state)
