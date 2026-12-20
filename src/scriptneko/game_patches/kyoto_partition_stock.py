# SPDX-License-Identifier: GPL-3.0-only
"""Private stock-relative transport for the exact Kyoto GAME partition profiles."""

from plugins.vn_dwpack.archive import VARIANT as PAC
from plugins.vn_hakuoki_fixed_controls.kyoto_singleton_roster import KyotoSingletonRosterLabels
from plugins.vn_hakuoki_gallery.gallery_tid import GalleryTid, ID as IMAGE, VARIANT as TID
from scriptneko.game_patches import edo_game_final_stock as gallery
from scriptneko.game_patches import kyoto_game2_stock as story
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode
from scriptneko.sdk import FormatError, GameAssetError


OWNER = 'profile_hakuoki_kyoto_winds:windows-589530-en-'
IDENTITIES = {(OWNER + stem + '-gallery-and-selected-story', version): parts
              for version, stem, parts in (('2.9.0', 'game0-game4', (0, 4)),
                                           ('2.10.0', 'game1', (1,)), ('2.11.0', 'game3', (3,)))}
STORY = story.STORY
ARCHIVE = 'vn_hakuoki_kyoto_gallery_partitions:partition-pac'
VARIANT = 'hakuoki-kyoto-en-exact-game-index-v1'
GAME = {part: f'data/GAME_EN{part:05d}.pac' for part in (0, 1, 3, 4)}
PINS = {STORY: story.PINS[STORY],
        GAME[0]: {'size': 1_573_419_566, 'sha256': 'ff4c6297448aef2eee237de9e09bc44ea8a7782c0d9a077eb1dee07935fca095'},
        GAME[1]: {'size': 1_574_404_230, 'sha256': '016501ef5124ca5b4054431a6bbf4cf4eed855f6d526242477fb93cecad43771'},
        GAME[3]: {'size': 1_576_747_341, 'sha256': 'b4af393366bba3c83a6a9e286ffb842b6334ec0e2e985f8dc0b3769bf7a20f6f'},
        GAME[4]: {'size': 18_571_184, 'sha256': 'eaa676b47c6fd9a716b669a227ef23e33b99fed61e2f1ff6e3d95a6308ccfe3a'}}
TABLES = {0: 'd99bc087c2422ca21e6329e90eb62952c17809d1cc821b2f97052934d41b7c9a',
          1: '5122bf2fb9150befe9d5981f6d8171e4dcb1f1eadcb02fa3b3aae50124427c56',
          3: '7dbe5a5c140439c565d5292038331f2963657528300d74924972d04c7319ffce',
          4: '506c87f67dc133aa455b23b021f05c5775d5e89d870943127367fc43c67942e4'}
require = story.require


def selected(profile, plan, outputs, extras):
    parts = IDENTITIES.get((profile.get('profile_id'), profile.get('version')))
    if parts is None:
        return None
    keys = {STORY, *(GAME[part] for part in parts)}
    files, rules = plan['files'], profile['sources']
    require(not extras and len(files) == len(outputs) == len(rules) == len(keys))
    require(keys == {row['name'] for row in files} == {row['name'] for row in rules} == {row['name'] for row in outputs})
    for row in files:
        name = row['name']
        if row['path'] != name or any(row[key] != value for key, value in PINS[name].items()):
            raise PatchError('source_changed')
    by_name = {item['name']: item for item in rules}
    require(all(row.get('sha256') == PINS[name]['sha256'] for name, row in by_name.items()))
    require(by_name[STORY]['archive'] == {'codec_id': 'vn_dwpack:archive', 'version': '1.0.0', 'config': {'variant': PAC}})
    require(by_name[STORY]['rules'] == [{'pattern': story.MEMBER, 'kind': 'dialogue', 'codec': {
        'codec_id': KyotoSingletonRosterLabels.format_id, 'version': '1.0.0', 'config': story.STORY_OPTION}}])
    from plugins.vn_hakuoki_kyoto_gallery_partitions.archive import KyotoOtherGalleryArchive
    from plugins.vn_hakuoki_kyoto_gallery_partitions.tables import TABLES as bindings

    codec = KyotoOtherGalleryArchive(bindings)
    catalogue = {}
    for part in parts:
        name = GAME[part]
        spec = by_name[name]
        require(bindings[part][0] == TABLES[part] and spec['archive'] == {'codec_id': ARCHIVE, 'version': '1.0.0',
            'config': {'variant': VARIANT, 'part': part, 'table_sha256': TABLES[part]}})
        require(spec['rules'] == [{'pattern': '*', 'kind': 'image', 'codec': {'codec_id': IMAGE,
            'version': GalleryTid.version, 'config': {'variant': TID}}}])
        table = codec.table(part)
        require(table['stock'] == PINS[name]['sha256'])
        catalogue[name] = [(member, extent, flag, digest,
                            [[logical, nested if logical is not None else None, at, size, header]
                             for logical, nested, at, size, header in leaves])
                           for member, extent, flag, digest, (leaves, _) in table['parents']]
    return catalogue


def write(item, original, target, destination, admission, checkpoint):
    name = item['name']
    require(name in PINS and item['original'] == PINS[name] and item['path'] == name)
    old, new = item['original']['size'], item['output']['size']
    try:
        if name == STORY:
            copies = story.story_copies(original, target, old, new, checkpoint)
        else:
            copies = gallery.copies(original, target, old, new, admission[name], allow_png=False, checkpoint=checkpoint)
    except (FormatError, GameAssetError, ValueError) as error:
        raise PatchError('invalid_outputs') from error
    result = encode(original, target, destination, old, new, copies, checkpoint)
    if (result['literal_bytes'] or result['original_sha256'] != item['original']['sha256']
            or result['output_sha256'] != item['output']['sha256']):
        raise PatchError('output_changed')
    return result
