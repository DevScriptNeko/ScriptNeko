# SPDX-License-Identifier: GPL-3.0-only
"""Compose the two qualified No Sleep Addressables records for one patch plan."""

from hashlib import sha256
from struct import pack_into

from plugins.vn_unity_container.catalog_hash import fingerprint
from plugins.vn_unity_container.nosleep_catalog import Catalog
from scriptneko.sdk import GameAssetError


PREFIX = 'NoSleepForKanameDate_Data/StreamingAssets/aa/'
BUILTIN = PREFIX + 'StandaloneWindows64/69b923348c4df9ad548573d6b86b9c62_unitybuiltinassets_fb10fb7273ef0d7466d6e9bf5957e262.bundle'
FONT_NAME = 'eff521c63cb5a19d3dd19d667babd456.bundle'
FONT = PREFIX + 'StandaloneWindows64/' + FONT_NAME
CATALOG = PREFIX + 'catalog.bin'
HASH = PREFIX + 'catalog.hash'
SETTINGS = PREFIX + 'settings.json'
TEXT = 'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_030_DatesCar'
FONT_DONOR = 'scriptneko-nosleep-fonts/noto-sans.ttf'
FONT_NOTICE = 'scriptneko-nosleep-fonts/ofl.txt'
EDITIONS = ('en', 'pl')
STOCK_CATALOG_SHA256 = '683a592f2d8c95b8c26191c9a402fa6de19cc7995937a5cc8bd8670b791c7075'
BUILTIN_OFFSET = 251315
FONT_OFFSET = 464054
STOCK_SIZE = {FONT: 70698966, BUILTIN: 241557}
MAX_TARGET_SIZE = {FONT: STOCK_SIZE[FONT] + 1024**2, BUILTIN: 4 * 1024**2}
CAPTURE = {
    BUILTIN: (241557, '000a8f07276ad8865365ab609ea1a0b56fba3145ecb5990ee3465e4a6922332c'),
    FONT: (70698966, '32f9bcec0cf35fad88c047b036dd6c656d7c18186784d63d2183e7d515995ed1'),
    CATALOG: (1502960, STOCK_CATALOG_SHA256),
    HASH: (32, 'f9ef56067391a2d402a00e1c34f636ef4d652edd1bab1e374b035556b571bde9'),
    SETTINGS: (864, '9a33fb9ced0d992ab5a23e5a4aaff8923a01235b2541da72e76a1d3fe4f4f10a'),
    TEXT: (3887, '30987cc24f16716ee680a8518263c9d46dff6ce30506214fbd151b13519a53ba'),
}
DONORS = {
    FONT_DONOR: (4 * 1024**2, 'bfb7bb691513f12e734dc346c03a03f784912432d7e3fa8e56efcf906fe86b3d'),
    FONT_NOTICE: (65536, 'cee9892f9f0cc8fe882c9e9537ee6a89621d86ee7ceaf70b02e2b2b1c25c061a'),
}
ORDINARY_EDITABLE = frozenset((TEXT, BUILTIN, CATALOG, HASH))


def require(condition, code, message):
    if not condition:
        raise GameAssetError(code, message)


def only_span_changed(stock, target, low, high):
    return len(stock) == len(target) and stock[:low] == target[:low] and stock[high:] == target[high:]


def composition(stock, stock_hash, image, image_hash, font, font_hash, *, builtin_bytes, font_bytes):
    """Combine independently verified codec outputs from the same exact stock catalog."""
    require(sha256(stock).hexdigest() == STOCK_CATALOG_SHA256 and fingerprint(stock) == stock_hash,
            'source_changed', 'The original No Sleep Addressables catalog differs')
    require(only_span_changed(stock, image, BUILTIN_OFFSET, BUILTIN_OFFSET + 8)
            and fingerprint(image) == image_hash, 'conflict', 'The image export changed unrelated catalog fields')
    require(only_span_changed(stock, font, FONT_OFFSET, FONT_OFFSET + 4)
            and fingerprint(font) == font_hash, 'conflict', 'The font generator changed unrelated catalog fields')
    baseline = Catalog(stock)
    original_builtin, original_font = baseline.target(BUILTIN), baseline.target(FONT_NAME)
    require((original_builtin.crc_offset, original_builtin.size_offset, original_builtin.crc, original_builtin.size)
            == (BUILTIN_OFFSET, BUILTIN_OFFSET + 4, 3437389355, STOCK_SIZE[BUILTIN])
            and (original_font.crc_offset, original_font.size_offset, original_font.crc, original_font.size)
            == (FONT_OFFSET - 4, FONT_OFFSET, 0, STOCK_SIZE[FONT]), 'source_changed',
            'The original catalog no longer owns the two exact bundle records')
    updated_builtin = Catalog(image).target(BUILTIN)
    updated_font = Catalog(font).target(FONT_NAME)
    require(type(builtin_bytes) is int and 0 < builtin_bytes <= MAX_TARGET_SIZE[BUILTIN]
            and updated_builtin.size == builtin_bytes and updated_builtin.crc != 0
            and (updated_builtin.crc_offset, updated_builtin.size_offset) == (BUILTIN_OFFSET, BUILTIN_OFFSET + 4),
            'conflict', 'Image bundle evidence does not match its native catalog record')
    require(type(font_bytes) is int and STOCK_SIZE[FONT] <= font_bytes <= MAX_TARGET_SIZE[FONT]
            and updated_font.size == font_bytes and updated_font.crc == 0
            and (updated_font.crc_offset, updated_font.size_offset) == (FONT_OFFSET - 4, FONT_OFFSET),
            'conflict', 'Font bundle evidence does not match its native catalog record')

    merged = bytearray(stock)
    pack_into('<II', merged, BUILTIN_OFFSET, updated_builtin.crc, updated_builtin.size)
    pack_into('<I', merged, FONT_OFFSET, updated_font.size)
    merged = bytes(merged)
    catalog = Catalog(merged)
    require(catalog.target(BUILTIN) == updated_builtin and catalog.target(FONT_NAME) == updated_font,
            'conflict', 'The final catalog did not preserve both independent bundle records')
    return merged, fingerprint(merged)


def donor_rows(uploaded, *, selected_profile, source_language, target_language):
    """Reserve exact virtual input names; never let the sidecars become installed extras."""
    donor_paths = {FONT_DONOR, FONT_NOTICE}
    reserved_prefix = FONT_DONOR.partition('/')[0]
    selected = {}
    remaining = []
    for row in uploaded:
        path = row['path']
        leaf = path.partition('/')[0]
        if leaf.casefold() != reserved_prefix:
            remaining.append(row)
            continue
        require(selected_profile and (source_language, target_language) == EDITIONS,
                'invalid', 'Select the optional English-to-Polish No Sleep font project')
        require(path in donor_paths and path not in selected, 'invalid', 'Choose the two exact No Sleep font inputs')
        maximum, digest = DONORS[path]
        require(type(row.get('size')) is int and 0 < row['size'] <= maximum and row.get('sha256') == digest,
                'upload_changed', 'The prepared font or license does not match its pinned local edition')
        selected[path] = row
    if selected_profile:
        require((source_language, target_language) == EDITIONS,
                'invalid', 'Select the optional English-to-Polish No Sleep font project')
        require(set(selected) == donor_paths, 'invalid', 'Provide both the font and its matching license')
        require(not remaining, 'conflict', 'Only the font and its license are accepted as uploads for this compact patch')
    return selected, remaining


def project_scope(plan, outputs):
    """Validate immutable native captures and the declared first compact release scope."""
    pinned = {row['name']: row for row in plan['files']}
    exported = {row['name']: row for row in outputs}
    require(len(pinned) == len(plan['files']) and len(exported) == len(outputs)
            and pinned.keys() == exported.keys(), 'conflict', 'The native export changed its physical layout')
    for path, (size, digest) in CAPTURE.items():
        row = pinned.get(path, {})
        require((row.get('path'), row.get('size'), row.get('sha256')) == (path, size, digest),
                'source_changed', 'The optional font release requires all six exact source carriers')
    changes = {name for name, row in pinned.items()
               if (row['size'], row['sha256']) != (exported[name]['size'], exported[name]['sha256'])}
    require(changes <= ORDINARY_EDITABLE, 'conflict', 'The optional font release cannot include other native edits')
    required_catalogue = {BUILTIN, CATALOG, HASH}
    require(not changes & required_catalogue or required_catalogue <= changes,
            'conflict', 'Built-in texture export must include its bundle, catalog, and matching hash together')
    return frozenset(changes)
