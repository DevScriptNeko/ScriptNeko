# SPDX-License-Identifier: GPL-3.0-only
"""The 25th Ward resources with named native messages, textures and two FIMG atlases."""
from collections.abc import Mapping
from pathlib import PurePosixPath

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from .coffee2_stream_package import TextRecord
from .freeze import configuration
from .grasshopper_message import GrasshopperMessageTable, VARIANT as MESSAGE_VARIANT
from .grasshopper_native import GrasshopperPackage, VARIANT as BASE_VARIANT, fail
from .ward_fimg import MAX_OBJECT, NAMES, decode

MESSAGE_CONFIG = {'variant': MESSAGE_VARIANT, 'table': 'MessageDic'}
FONT_NAMES = {1083: 'FontImage_FTT_RodinNTLG_DB', 1103: 'FontImage_DotGothic12M'}
VARIANT = 'ward-unity56-resource-fonts-and-textures-v1'


class WardResourcePackage(GrasshopperPackage):
    codec_id = 'vn_unity_container:ward-resource-fonts-textures'
    unity_versions = ('5.6.4p4',)

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping)
                or config.get('variant') != VARIANT or config.get('unity_version') != '5.6.4p4'
                or config.get('asset_file') != 'The25thWard_Data/resources.assets'):
            fail('config', 'Select the exact Ward resources package')
        GrasshopperPackage.validate_config(dict(config, variant=BASE_VARIANT))

    def inspect(self, sources, config, *, context):
        config = configuration(config)
        base = super().inspect(sources, config, context=context)
        asset = config['asset_file']
        stream = sources[asset]
        index = base.state.asset_index
        members = list(base.members)
        selected = set()
        for member in index.members:
            pid = member.state.path_id
            if pid not in FONT_NAMES:
                continue
            if member.state.class_id != 49 or not 32 <= member.size <= MAX_OBJECT:
                fail('variant', 'Ward font object does not match its pinned class and size')
            offset = index.state.data_offset + member.state.relative_offset
            font = decode(self.serialized.read(stream, offset, member.size))
            if font.name != FONT_NAMES[pid]:
                fail('variant', 'Ward font object does not match the pinned name')
            basename = PurePosixPath(member.name).stem
            members.append(ArchiveMember(member.key, f'class-49/{basename}.fimg-atlas', member.size,
                                         TextRecord(asset, offset, font.name.encode('ascii'), b'')))
            selected.add(pid)
        if selected != FONT_NAMES.keys():
            fail('sources', 'The required Ward font objects are missing')
        return ArchiveIndex(self.codec_id, tuple(members), base.state)

    @staticmethod
    def is_font(entry):
        return not entry.envelope and entry.prefix in {name.encode('ascii') for name in NAMES}

    def max_text_replacement_size(self, entry):
        return MAX_OBJECT if self.is_font(entry) else super().max_text_replacement_size(entry)

    def validate_text_replacement(self, entry, original, raw):
        if not self.is_font(entry):
            super().validate_text_replacement(entry, original, raw)
            if original == raw:
                return
            adapter = GrasshopperMessageTable()
            try:
                before = adapter.parse(entry.envelope + original, MESSAGE_CONFIG)
                after = adapter.parse(entry.envelope + raw, MESSAGE_CONFIG)
                if tuple(u.key for u in before.units) != tuple(u.key for u in after.units):
                    fail('metadata', 'Ward message edits must preserve all native unit keys')
                edits = {old.key: new.source for old, new in zip(before.units, after.units, strict=True)
                         if old.source != new.source}
                if adapter.render(before, edits, MESSAGE_CONFIG) != entry.envelope + raw:
                    fail('metadata', 'Ward message edits may modify only text in the selected language')
            except FormatError as error:
                raise GameAssetError('variant', 'Invalid Ward message edit') from error
            return
        baseline = decode(original)
        after = decode(raw)
        end = baseline.image_start + baseline.image_size
        if (baseline.name.encode('ascii') != entry.prefix or len(raw) != len(original)
                or after.image_start != baseline.image_start or after.image_size != baseline.image_size
                or raw[:baseline.image_start] != original[:baseline.image_start] or raw[end:] != original[end:]):
            fail('metadata', 'Ward font edits may modify only the existing bitmap bytes')
