# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative delivery for the exact English Kyoto GAME2 and scene 406."""

from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from tempfile import TemporaryFile

from plugins.vn_dwpack.archive import VARIANT as PAC, DwPackArchive, directory, member_data
from plugins.vn_hakuoki_fixed_controls.kyoto_singleton_roster import KyotoSingletonRosterLabels
from plugins.vn_hakuoki_gallery.gallery_tid import ID as IMAGE, VARIANT as TID, GalleryTid
from scriptneko.game_patches import edo_game_final_stock as gallery
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact
from scriptneko.sdk import FormatError, GameAssetError


IDENTITY = ('profile_hakuoki_kyoto_winds:windows-589530-en-game2-character-gallery-and-selected-story', '2.8.0')
STORY, GAME2 = 'data/STORY_EN00000.pac', 'data/GAME_EN00002.pac'
PINS = {
    STORY: {'size': 22_551_134, 'sha256': '7c4f5c0e5caf1287ab0404caa27d0340e7c4b2d086aed0b812c223cb43f6ebb9'},
    GAME2: {'size': 1_577_021_098, 'sha256': '0856a066d60e9f6b32c1e7bdc9a6b9f6f5e4d5351ee0b7a2bc5e85c6fe440318'},
}
TABLE_PIN = 'b7aa24c61eb4b96c925087ff91ddeb690a3dfa1d8775b10b621edf167c0657f9'
GALLERY_CODEC = 'vn_hakuoki_kyoto_gallery_index:game2-gallery-pac'
GALLERY_OPTION = {'variant': 'hakuoki-kyoto-en-exact-game2-gallery-pac-v1', 'table_sha256': TABLE_PIN}
MEMBER = 'script/en/406.dat'
STORY_OPTION = {'variant': 'hakuoki-stcm2l-fixed-native-controls-v2'}
BLOCK = 1024**2
require = gallery.require


def load_catalogue():
    from plugins.vn_hakuoki_kyoto_gallery_index.archive import KyotoGame2Archive
    from plugins.vn_hakuoki_kyoto_gallery_index.tables import CATALOGUE

    return KyotoGame2Archive(CATALOGUE, TABLE_PIN).table()


def expected_sources():
    return [
        {'name': STORY, 'sha256': PINS[STORY]['sha256'],
         'archive': {'codec_id': 'vn_dwpack:archive', 'version': '1.0.0', 'config': {'variant': PAC}},
         'rules': [{'pattern': MEMBER, 'kind': 'dialogue', 'codec': {
             'codec_id': KyotoSingletonRosterLabels.format_id, 'version': '1.0.0', 'config': STORY_OPTION}}]},
        {'name': GAME2, 'sha256': PINS[GAME2]['sha256'],
         'archive': {'codec_id': GALLERY_CODEC, 'version': '1.0.0', 'config': GALLERY_OPTION},
         'rules': [{'pattern': 'gallery/*/*.tid', 'kind': 'image', 'codec': {
             'codec_id': IMAGE, 'version': GalleryTid.version, 'config': {'variant': TID}}}]},
    ]


def selected(profile, plan, outputs, extras):
    if (profile.get('profile_id'), profile.get('version')) != IDENTITY:
        return None
    files = plan['files']
    require(not extras and len(files) == len(outputs) == len(PINS)
            and {row['name'] for row in files} == {row['name'] for row in outputs} == PINS.keys()
            and profile['sources'] == expected_sources())
    for row in files:
        name = row['name']
        if row['path'] != name or any(row[key] != value for key, value in PINS[name].items()):
            raise PatchError('source_changed')
    table = load_catalogue()
    require(table['stock'] == PINS[GAME2]['sha256'])
    return [(name, expanded, flag, digest, leaves) for name, expanded, flag, digest, (leaves, _) in table['parents']]


def canonical_story(raw, edited):
    format_codec = KyotoSingletonRosterLabels()
    before = format_codec.parse(raw, STORY_OPTION)
    after = format_codec.parse(edited, STORY_OPTION)
    changes = {}
    for initial, updated in zip(before.units, after.units, strict=True):
        require(replace(initial, source=updated.source) == updated)
        if initial.source != updated.source:
            changes[initial.key] = updated.source
    require(bool(changes) and format_codec.render(before, changes, STORY_OPTION) == edited)


def story_copies(stock, output, stock_size, output_size, checkpoint):
    initial, base, _ = directory(stock)
    final, output_base, _ = directory(output)
    require(base == output_base and len(initial) == len(final) and stock_size < output_size)
    ordinal, = (i for i, member in enumerate(initial) if member.name == MEMBER)
    original, edited = initial[ordinal], final[ordinal]
    require(original.name == edited.name and original.compressed == edited.compressed == 1
            and edited.offset == stock_size and output_size == stock_size + edited.stored)
    body = member_data(output, edited)
    canonical_story(member_data(stock, original), body)
    archive = DwPackArchive()
    options = {'variant': PAC}
    with TemporaryFile() as computed:
        index = archive.inspect(stock, options)
        archive.rebuild(stock, index, {f'member-{ordinal:05d}': BytesIO(body)}, computed, options)
        require(computed.seek(0, 2) == output_size)
        for offset in range(0, output_size, BLOCK):
            checkpoint()
            width = min(output_size - offset, BLOCK)
            require(exact(computed, offset, width) == exact(output, offset, width))
    payload_end = original.record + 16
    return [(0, 0, original.record), (payload_end, payload_end, stock_size - payload_end)]


def write(item, original, target, destination, admission, checkpoint):
    name = item['name']
    require(name in PINS and item['original'] == PINS[name] and item['path'] == name)
    old, new = item['original']['size'], item['output']['size']
    try:
        if name == STORY:
            spans = story_copies(original, target, old, new, checkpoint)
        else:
            spans = gallery.copies(original, target, old, new, admission, allow_png=False, checkpoint=checkpoint)
    except (FormatError, GameAssetError, ValueError) as error:
        raise PatchError('invalid_outputs') from error
    result = encode(original, target, destination, old, new, spans, checkpoint)
    if (result['literal_bytes'] or result['original_sha256'] != item['original']['sha256']
            or result['output_sha256'] != item['output']['sha256']):
        raise PatchError('output_changed')
    return result
