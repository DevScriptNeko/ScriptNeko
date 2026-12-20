# SPDX-License-Identifier: GPL-3.0-only
"""Stock-dependent installer transport for the exact loose OXENFREE raster profile."""

from hashlib import sha256

from scriptneko.game_patches import short_resize_stock_delta, short_stock_delta
from scriptneko.game_patches.reader import require


PROFILE = ('profile_oxenfree_loose_platform_rasters:windows-steam-388880-platform-images', '1.0.0')
PREFIX = 'OXENFREE_Data/StreamingAssets/'
STOCK = {PREFIX + name: (size, pin) for name, size, pin in (
    ('SaveIcon.png', 37725, '3491113bd8f6dfbf9f90d713fa3d5dae326a616ada5d4adb3e45253627db5cb0'),
    ('SaveIconVita.png', 20995, '30f2f5ecd6e9aa3ade08cd93720b63530eed62ee3be136bd736f2ebd57363fc1'),
    ('PSP2SessionImage.jpg', 49063, '5b17f78872a739fa0a2274aded3c453bce09bd1115fc9deaceb81dcedda9c8ed'),
)}


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def validate_plan(profile, plan, extras):
    if matches(profile):
        rows = plan['files']
        require(not extras and len(rows) == len(STOCK)
                and {row['path'] for row in rows} == set(STOCK), 'invalid_outputs')
        require(all(row['name'] == row['path'] and (row['size'], row['sha256']) == STOCK[row['name']]
                    for row in rows), 'source_changed')


def dialect(original, output):
    if original['size'] == output['size']:
        return short_stock_delta
    require(short_resize_stock_delta.valid_sizes(original['size'], output['size']), 'invalid_outputs')
    return short_resize_stock_delta


def write(item, original, target, destination, checkpoint):
    before, after = item['original'], item['output']
    require(item['name'] == item['path'] and STOCK.get(item['path']) == (before['size'], before['sha256']), 'source_changed')
    codec = dialect(before, after)
    require(codec.ALGORITHM == item['payload']['algorithm'], 'invalid_outputs')
    inputs = []
    for handle, expected, code in ((original, before, 'source_changed'), (target, after, 'output_changed')):
        checkpoint()
        handle.seek(0)
        data = handle.read(expected['size'] + 1)
        require(len(data) == expected['size'] and sha256(data).hexdigest() == expected['sha256'], code)
        inputs.append(data)
    wire = codec.encode(*inputs)
    require(codec.decode(inputs[0], wire, output_size=after['size']) == inputs[1], 'output_changed')
    destination.write(wire)
    return {'original_sha256': before['sha256'], 'output_sha256': after['sha256'], 'literal_bytes': 0}
