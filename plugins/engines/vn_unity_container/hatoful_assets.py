"""Hatoful Boyfriend exact Unity 5.3.4f1 native story/graphics package.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from struct import unpack_from

from scriptneko.sdk import FormatError, GameAssetError

from .hatoful_dialogue import HatofulDialogue, VARIANT as TEXT
from .root_letter_assets import RootLetterAssets
from .root_letter_texture import RootLetterTexture
from .serialized_v15 import VARIANT as SERIALIZED, VERSION
from .v15_batch import V15BatchArchiveCodec

ID = 'vn_unity_container:hatoful-native'
VARIANT = 'hatoful-v15-assets-stream-v1'
IMAGE = 'hatoful-v15-texture2d-v1'
NAMES = {'resources', 'sharedassets0', 'sharedassets1'}


def paths(config):
    path = f'hatoful_Data/{config["resource"]}.assets'
    return path, path + '.resS'


class HatofulAssets(RootLetterAssets):
    codec_id = ID
    archive_config = {'variant': SERIALIZED, 'unity_version': VERSION}
    allow_inline = True
    dialogue_format = HatofulDialogue
    dialogue_config = {'variant': TEXT}
    native_paths = staticmethod(paths)

    def __init__(self):
        self.archive = V15BatchArchiveCodec()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'resource'}
                or config['variant'] != VARIANT or type(config['resource']) is not str
                or config['resource'] not in NAMES):
            raise GameAssetError('config', 'Select the explicit Hatoful Boyfriend v15 asset package')

    @staticmethod
    def archive_digest(native):
        return bytes.fromhex(native.state.source_sha256)

    def dialogue_name(self, assets, start, size):
        if not 12 <= size <= 2 * 1024 * 1024:
            return None
        raw = self.archive.read(assets, start, size)
        try:
            doc = HatofulDialogue().parse(raw, self.dialogue_config)
        except FormatError:
            return None
        if not doc.units:
            return None
        length, = unpack_from('<I', raw)
        return raw[4:4 + length].decode('utf8')


class HatofulTexture(RootLetterTexture):
    codec_id = 'vn_unity_container:hatoful-texture'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': IMAGE}:
            raise GameAssetError('config', 'Select the explicit Hatoful Boyfriend v15 texture variant')
