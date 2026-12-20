# SPDX-License-Identifier: GPL-3.0-only
"""Retain the two exact native speech roles of shared caption strings."""
from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import FormatError, GameAssetError

from .birth_keyboard_titles import BirthKeyboardTitles, RESET_ID, TITLE_IDS, TITLE_KEYS
from .birth_code import speaker_name
from .birth_format import BirthVngen, HEADER, strg


# Each string has one authenticated native speech call in the unchanged CODE.
# The same STRG record is reused by UI calls, which need no speaker identity.
_SPEECH = {
    3286: (3167, '3929667bea36bcf374dce9d01d44c2250b90cf1ad5d7f5b1148f02e249aa6b84'),
    7431: (407, '7021db8687be1dfdbf5705ff61ae83a79d2c04b3d668a819ae13993be51be1e2'),
}
_SPEECH_KEYS = {f'strg-{slot:05d}': (actor, digest) for slot, (actor, digest) in _SPEECH.items()}


def original_actor(table, actor, digest):
    if not 0 <= actor < len(table):
        raise GameAssetError('layout', 'Birth ME Code shared-caption actor slot is absent')
    label = speaker_name(table[actor][2])
    if label is None or sha256(label.encode('utf-8')).hexdigest() != digest:
        raise GameAssetError('layout', 'Birth ME Code shared-caption actor differs from its native call site')
    return label


class BirthSharedDialogueText(BirthVngen):
    format_id = 'vn_gamemaker_txtr:birth-vngen-shared-dialogue-roles'

    def parse(self, raw, config):
        document = super().parse(raw, config)
        by_key = {unit.key:unit for unit in document.units}
        if not (TITLE_KEYS | _SPEECH_KEYS.keys()) <= by_key.keys():
            raise FormatError('layout', 'Birth ME Code shared dialogue or keyboard title slot is absent')
        _, address, _, _ = HEADER.unpack_from(raw)
        table = strg(raw[document.state[0]:], address)
        used = {table[RESET_ID][2].casefold(): f'keyboard reset STRG {RESET_ID}'}
        for identity in TITLE_IDS:
            key = f'strg-{identity:05d}'
            unit = by_key[key]
            if unit.speaker and key not in _SPEECH_KEYS:
                raise FormatError('layout', 'Birth ME Code keyboard title carries an unexpected source actor')
            value = unit.source.casefold()
            if value in used:
                raise FormatError('control', f'Keyboard title STRG {identity} duplicates {used[value]}')
            used[value] = f'STRG {identity}'
        for key,(actor,digest) in _SPEECH_KEYS.items():
            try:
                expected = original_actor(table, actor, digest)
            except GameAssetError as error:
                raise FormatError('layout', str(error)) from error
            if by_key[key].speaker != expected:
                raise FormatError('layout', 'Birth ME Code shared-caption actor metadata differs from its source')
        return replace(document,format_id=self.format_id)

    def render(self, document, replacements, config):
        native = super().render(document,replacements,config)
        self.parse(native,config)
        return native


class BirthSharedDialogueArchive(BirthKeyboardTitles):
    codec_id = 'vn_gamemaker_txtr:form-birth-vngen-shared-dialogue-roles'
    native_variant = 'form-gamemaker17-birth-vngen-shared-dialogue-roles-fixed-v1'

    def __init__(self, checkpoint=lambda:None):
        super().__init__(checkpoint)
        self.text = BirthSharedDialogueText()

    def qualify_text(self, strings, string_base, code, code_base, functions):
        previous = super().qualify_text(strings, string_base, code, code_base, functions)
        table = strg(strings,string_base)
        names = {slot:original_actor(table, *definition) for slot,definition in _SPEECH.items()}
        slots = {slot:speaker for slot,_,speaker in previous}
        if not names.keys() <= slots.keys() or any(slots[slot] is not None for slot in names):
            raise GameAssetError('layout', 'Birth ME Code shared-role projection does not match the baseline')
        return tuple((slot, size, names.get(slot,speaker)) for slot,size,speaker in previous)
