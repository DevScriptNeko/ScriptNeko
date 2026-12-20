# SPDX-License-Identifier: GPL-3.0-only
"""Format projection for the five exact Hatoful title-scene MenuBar text fields."""

from collections.abc import Mapping
from hashlib import sha256
from struct import pack, unpack_from

from scriptneko.sdk import Document, FormatError, Unit

FORMAT = 'vn_hatoful_menu_labels:title-menu-text'
VARIANT = 'hatoful-title-menu-textmesh-v1'
WITNESSES = {
    1081: '2f90090e13784f5049bd239a811cef8a0b53e280cf653a508ef6a22bf4d3435a',
    1085: '270491bb8a23bd20e0380f3f878316aa8c86de31b60788165db719b0c5d4c2c5',
    1107: '122c40a169dd4118cec54083092459562deea2b4f9d17fb64ecff9b3ad55ab3b',
    1135: '3468e7a405105f49bc6eec17adee174856179bef744f17c5c5c44bf0005c3f86',
    1138: '00dc69a8f6dfa28d199e49b25e1ce9254bb56b4c55dc6f464f8c754ffb01fbf6',
}


class HatofulMenuLabel:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'path_id'}
                or config['variant'] != VARIANT or type(config['path_id']) is not int
                or config['path_id'] not in WITNESSES):
            raise FormatError('config', 'Select one qualified Hatoful title MenuBar text field')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 64 < len(raw) <= 320:
            raise FormatError('bounds', 'Hatoful title menu TextMesh has an unsupported extent')
        size, = unpack_from('<I', raw, 12)
        end = 16 + size
        stop = end + (-size % 4)
        if (not 0 < size <= 255 or len(raw) != stop + 48 or any(raw[end:stop])
                or sha256(raw[:12] + raw[stop:]).hexdigest() != WITNESSES[config['path_id']]):
            raise FormatError('structure', 'Hatoful title menu PPtrs or text padding differ')
        try:
            text = raw[16:end].decode('utf8')
        except UnicodeDecodeError as error:
            raise FormatError('encoding', 'Hatoful title menu text must be UTF-8') from error
        if not text.isprintable():
            raise FormatError('text', 'Hatoful title menu label must be printable on one line')
        return Document(FORMAT, raw, (Unit(f'menu-label-{config["path_id"]}', text),), stop)

    def render(self, document, translations, config):
        if not isinstance(document, Document) or not isinstance(translations, Mapping):
            raise FormatError('contract', 'Expected one inspected title menu label')
        native = self.parse(document.raw, config)
        if native != document or native.state != document.state:
            raise FormatError('snapshot', 'Hatoful title menu projection changed since import')
        unit, = native.units
        if not translations:
            return native.raw
        if set(translations) != {unit.key}:
            raise FormatError('key', 'Select the admitted title menu label')
        text = translations[unit.key]
        if type(text) is not str or not text.isprintable():
            raise FormatError('text', 'Enter one printable line')
        data = text.encode('utf8')
        if len(data) > 255:
            raise FormatError('limit', 'Hatoful title menu label exceeds 255 UTF-8 bytes')
        return native.raw[:12] + pack('<I', len(data)) + data + bytes(-len(data) % 4) + native.raw[native.state:]
