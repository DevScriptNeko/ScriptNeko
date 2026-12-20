"""Loose Unity textures with contextual UI in the shared resources file.

SPDX-License-Identifier: GPL-3.0-only
"""

from hashlib import sha256
from pathlib import PurePosixPath

from .archive import _size

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .coffee2_stream_package import TextRecord
from .freeze import configuration
from .oxenfree_assets import OxenfreeTextureWriter, UNITY
from .oxenfree_contextual import DESKTOP, UI_FILE, UI_PATHS, header
from .oxenfree_dialogue import MAX_BYTES
from .oxenfree_localization import OxenfreeLocalizationReference, VARIANT as UI_VARIANT

RESOURCE_ROOT = PurePosixPath(UI_FILE).parent


class OxenfreeLoosePackage(OxenfreeTextureWriter):
    codec_id = 'vn_unity_container:oxenfree-loose-textures-ui'

    def resource_output_limit(self, index, resource):
        # All 67 exact stock textures can legally be approved at once.
        if resource == 'OXENFREE_Data/sharedassets7.assets.resS' and index.state.files == (
                ('OXENFREE_Data/sharedassets7.assets', 1254596, bytes.fromhex('8948814adfcca5737f075ce3b34005a98916c69e61b3f72905277723bcd3026d')),
                ('OXENFREE_Data/sharedassets7.assets.resS', 190824720, bytes.fromhex('8aef332cf4f31fede83a1569d6ac2a1855c3e94e73f8cec380ec3203f4743eac'))):
            return 382000000
        return super().resource_output_limit(index, resource)

    def package_witness(self, sources, name, config, index):
        # The host independently verifies a rebuilt package using the normal reader.
        stream = sources[name]
        size = _size(stream)
        if (name != 'OXENFREE_Data/sharedassets7.assets.resS' or config['asset_file'] != 'OXENFREE_Data/sharedassets7.assets'
                or size <= self.max_source):
            return super().package_witness(sources, name, config, index)
        if size > 382000000 or not 1254596 < index.state.size < 2 * 1024**2 or index.state.data_offset != 13856:
            raise GameAssetError('limit', 'Native OXENFREE output exceeds its exact retained asset extent')
        body = b''.join(self.serialized.blocks(sources['OXENFREE_Data/sharedassets7.assets'], 13856, 1254596 - 13856))
        if sha256(body).hexdigest() != '0a0446537e18452849b2220fd4827f44cdd22b57b9df8097be71fa184cd89c18':
            raise GameAssetError('source_changed', 'Native OXENFREE output lost its exact original asset data')
        full, stock, seen = sha256(), sha256(), 0
        for piece in self.serialized.blocks(stream, 0, size):
            full.update(piece)
            if seen < 190824720:
                stock.update(piece[:190824720 - seen])
            seen += len(piece)
        if seen != size or _size(stream) != size or stock.hexdigest() != '8aef332cf4f31fede83a1569d6ac2a1855c3e94e73f8cec380ec3203f4743eac':
            raise GameAssetError('source_changed', 'Native OXENFREE output lost its exact original sidecar prefix')
        return size, full.digest()

    @staticmethod
    def validate_config(config):
        OxenfreeTextureWriter.validate_config(config)
        asset = PurePosixPath(config['asset_file'])
        if (config['unity_version'] != UNITY or asset.parent != RESOURCE_ROOT or asset.suffix != '.assets'
                or tuple(config['resource_files']) != (str(asset) + '.resS',)
                or config.get('resource_aliases')):
            raise GameAssetError('config', 'Select an exact OXENFREE loose SerializedFile and its paired resS')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale not in DESKTOP:
            raise GameAssetError('context', 'Select an OXENFREE desktop source language')

    def inspect(self, sources, config, *, context):
        config = configuration(config)
        index = super().inspect(sources, config, context=context)
        if config['asset_file'] != UI_FILE:
            return index
        native = index.state.asset_index
        members = tuple(member for member in native.members
                        if member.state.class_id == 114 and member.state.path_id in UI_PATHS)
        if len(members) != len(UI_PATHS):
            raise GameAssetError('variant', 'OXENFREE resource package requires all native UI categories')
        envelope = header(b'u', context.source_locale)
        text = tuple(ArchiveMember(
            member.key, member.name, member.size + len(envelope),
            TextRecord(UI_FILE, native.state.data_offset + member.state.relative_offset, b'', b'', envelope),
        ) for member in members)
        return ArchiveIndex(self.codec_id, index.members + text, index.state)

    def max_text_replacement_size(self, entry):
        return MAX_BYTES

    def validate_text_replacement(self, entry, original, raw):
        codec = OxenfreeLocalizationReference()
        config = {'variant': UI_VARIANT, 'source_locale': DESKTOP[entry.envelope[-1]]}
        try:
            old = codec.parse(original, config)
            edited = codec.parse(raw, config)
            if tuple(u.key for u in old.units) != tuple(u.key for u in edited.units):
                raise GameAssetError('identity', 'OXENFREE resource edits must retain all selected text keys')
            changes = {after.key: after.source for before, after in zip(old.units, edited.units, strict=True)
                       if before.source != after.source}
            if codec.render(old, changes, config) != raw:
                raise GameAssetError('metadata', 'OXENFREE resource edit changed a protected native field')
        except FormatError as error:
            raise GameAssetError('variant', 'Invalid OXENFREE UI resource replacement') from error
