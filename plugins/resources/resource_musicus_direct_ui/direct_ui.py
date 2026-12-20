# SPDX-License-Identifier: GPL-3.0-only
"""English build's direct-use YOX interface fields, bounded by their source slots."""

from dataclasses import dataclass

from plugins.vn_yox_plain.modal_ui import MODAL_FIELDS, MusicusModalUi, MusicusModalUiArchive, modal_wire
from plugins.vn_yox_plain.voice_settings import SLOT_SIZE
from scriptneko.sdk import FormatError


OWNER = 'resource_musicus_direct_ui'
FORMAT = OWNER + ':direct-use-modal-ui-en'
ARCHIVE = OWNER + ':fixed-ui-direct-use'


@dataclass(frozen=True)
class DirectLabel:
    row: int
    column: int
    stock_bytes: int
    prefix: str = ''
    suffix: str = ''

    @property
    def offset(self):
        return 32 + (self.row*4+self.column)*SLOT_SIZE


LABELS = {
    'save-corruption-suffix': DirectLabel(128,0,10,suffix='.'),
    'save-delete-failed-line-one': DirectLabel(135,0,32,prefix='\u3000',suffix='。'),
    'save-delete-failed-line-two': DirectLabel(135,1,14),
    'save-delete-failed-line-three': DirectLabel(135,2,22,suffix='。'),
    'save-new-data': DirectLabel(139,0,8),
    'save-no-data': DirectLabel(140,0,7),
    'save-play-time-caption': DirectLabel(143,0,11,suffix=': '),
    'save-date-caption': DirectLabel(144,0,6,suffix=': '),
    'except-screen-settings-suffix': DirectLabel(416,0,23,suffix='.'),
    'settings-proceed-question': DirectLabel(417,0,8,suffix='?'),
    'title-return-status': DirectLabel(418,0,26,suffix='.'),
    'title-return-proceed-question': DirectLabel(419,0,8,suffix='?'),
    'name-required-row-558': DirectLabel(558,0,26,suffix='。'),
    'name-required-row-563': DirectLabel(563,0,24,suffix='。'),
    'name-reset-prompt': DirectLabel(565,0,26,suffix='。'),
    'name-reset-confirmation': DirectLabel(565,1,16,suffix='？'),
    'upload-in-progress-label': DirectLabel(731,0,21,suffix='...'),
    'upload-failed-label': DirectLabel(732,0,28,suffix='。'),
}
FIELDS = tuple(sorted((*MODAL_FIELDS,*((key,label.offset,None) for key,label in LABELS.items())),
                      key=lambda row: row[1]))
DOC_SKELETON = 'ab5ada04d04b5411e78ccd8e24df060f0e31d9514688e656a555fe701327fdfd'
ARCHIVE_SKELETON = '512e1b926d0b731b57744cb97ddee8c7781007bd3f14b32c957b33209905cd55'


def direct_wire(key, text, suffix):
    label = LABELS.get(key)
    if label is None:
        return modal_wire(key,text,suffix)
    if type(text) is not str or not text.startswith(label.prefix) or not text.endswith(label.suffix):
        raise FormatError('spacing','Preserve the fixed label prefix and ending')
    body = text.removeprefix(label.prefix).removesuffix(label.suffix)
    if not body or body != body.strip() or any(
        char.isdecimal() or char in '%@{}' or ord(char)<32 or ord(char)==127 for char in body
    ):
        raise FormatError('text','Use a fixed nonempty label without numbers, placeholders or control characters')
    try:
        encoded = text.encode('cp932')
    except UnicodeError as error:
        raise FormatError('encoding','This exact MUSICUS! UI field requires CP932 text') from error
    if len(encoded)>label.stock_bytes or encoded.decode('cp932')!=text:
        raise FormatError('limit','This MUSICUS! label exceeds its original CP932 byte allowance')
    return encoded.ljust(SLOT_SIZE,b'\0')


class MusicusDirectUseUi(MusicusModalUi):
    format_id = FORMAT
    config = {'variant':'musicus-en-direct-use-modal-labels-v1'}
    fields = FIELDS
    skeleton = DOC_SKELETON
    wire = staticmethod(direct_wire)


class MusicusDirectUseArchive(MusicusModalUiArchive):
    codec_id = ARCHIVE
    config = {'variant':'musicus-plain-yox-fixed-ui-direct-use-v1'}
    document = MusicusDirectUseUi
    skeleton = ARCHIVE_SKELETON
