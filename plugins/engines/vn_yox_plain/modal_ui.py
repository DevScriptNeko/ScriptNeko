# SPDX-License-Identifier: GPL-3.0-only
"""Exact additional confirmation prompts and music status in the English build."""

from scriptneko.sdk import FormatError

from .fixed_ui import FIELDS, SLOT_SIZE, MusicusFixedUi, MusicusFixedUiArchive, label_wire


EXTRA = {
    'return-to-title-message': (129, 0),
    'return-to-title-confirmation': (130, 0),
    'delete-save-message': (134, 0),
    'delete-save-confirmation': (134, 1),
    'music-menu-prompt': (440, 0),
    'music-status-suffix': (473, 0),
}
MODAL_FIELDS = tuple(sorted((*FIELDS, *((key, 32 + (row * 4 + col) * SLOT_SIZE, None)
                                       for key, (row, col) in EXTRA.items())), key=lambda field: field[1]))


def modal_wire(key, text, suffix):
    if key not in EXTRA:
        return label_wire(key, text, suffix)
    status = key == 'music-status-suffix'
    budget = 11 if status else SLOT_SIZE - 1
    if (type(text) is not str or not text.strip() or len(text) > budget
            or any(ord(char) < 32 or ord(char) == 127 for char in text)):
        raise FormatError('text', 'Use nonempty plain text within the native UI slot budget')
    stripped = text.strip()
    if text != (' ' + stripped if status else stripped):
        raise FormatError('spacing', 'Preserve the original UI label boundary spacing')
    try:
        wire = text.encode('cp932')
    except UnicodeError as error:
        raise FormatError('encoding', 'MUSICUS! UI text must be representable in CP932') from error
    if len(wire) > budget or wire.decode('cp932') != text:
        raise FormatError('limit', 'MUSICUS! UI text exceeds the native CP932 display slot')
    return wire.ljust(SLOT_SIZE, b'\0')


class MusicusModalUi(MusicusFixedUi):
    format_id = 'vn_yox_plain:musicus-fixed-modal-ui-en'
    config = {'variant': 'musicus-en-voice-track-modal-labels-v1'}
    fields = MODAL_FIELDS
    skeleton = 'ccb26a16c113ab5c73d4d5579a4d528281f074192892ce721ddcbaf9bc77e920'
    wire = staticmethod(modal_wire)


class MusicusModalUiArchive(MusicusFixedUiArchive):
    codec_id = 'vn_yox_plain:musicus-fixed-ui-v3'
    config = {'variant': 'musicus-plain-yox-fixed-en-ui-v3'}
    document = MusicusModalUi
    skeleton = '7b59d434e6c4a7f7fac401d220f990e04075e913031817fc8019a60383bd513d'
