# SPDX-License-Identifier: GPL-3.0-only
"""Private stock-relative patch transport for the exact Edo English dictionary."""

from io import BytesIO
from tempfile import TemporaryFile

from plugins.vn_dwpack import archive as dw
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact
from scriptneko.sdk import FormatError, GameAssetError

from plugins.vn_hakuoki_edo_dictionary import dictionary as codec


IDENTITY = ('profile_hakuoki_edo_blossoms:windows-733340-en-system-lang-dictionary', '2.22.0')
STORY = 'data/SYSTEM_LANG00000.pac'
MEMBER = 'database/dbdictionary.gbin'
STOCK = {'size': 25_455_367, 'sha256': 'b722af74e822ddbaf9399fc7d6748dc7d8dbc33525f068f56cc1b1fbe173cacb'}
TABLE_SHA = 'd9a8f105161833d776b54aeb4498a5f003b02e5ccf75322395b583c78a80d39a'
CPK = {'size': 116_511, 'sha256': '396faba5339d37f94e0ed83b7fb2a45f59eb6373af74cfdae6153692f0d94d8d'}
PAC = {'variant': dw.VARIANT}
BLOCK = 1024**2


def require(condition):
    if not condition:
        raise PatchError('invalid_outputs')


def selected(profile, plan, outputs, extras):
    if (profile.get('profile_id'), profile.get('version')) != IDENTITY:
        return False
    require(not extras and len(profile['sources']) == len(plan['files']) == len(outputs) == 1)
    source, = profile['sources']
    original, = plan['files']
    target, = outputs
    require(original['path'] == original['name'] == source['name'] == target['name'] == STORY)
    if any(original[key] != value for key, value in STOCK.items()):
        raise PatchError('source_changed')
    require(source['sha256'] == STOCK['sha256'] and source['archive'] == {'codec_id': 'vn_dwpack:archive', 'version': '1.0.0', 'config': PAC})
    require(source['rules'] == [{'kind': 'dialogue', 'pattern': MEMBER,
        'codec': {'codec_id': codec.FORMAT, 'version': codec.EdoEnglishDictionary.version, 'config': codec.CONFIG}}])
    return True


def verify(original, target, original_size, output_size, checkpoint):
    old, base, _ = dw.directory(original)
    new, later, _ = dw.directory(target)
    require(25_455_367 == original_size < output_size <= original_size + 2*codec.MAX_BYTES)
    require(len(old) == len(new) == 306 and base == later and old[132].name == new[132].name == MEMBER)
    before, after = old[132], new[132]
    require(after.offset == original_size and output_size == original_size + after.stored)
    codec_instance = codec.EdoEnglishDictionary()
    original_member, final_member = dw.member_data(original, before), dw.member_data(target, after)
    first, last = (codec_instance.parse(body, codec.CONFIG) for body in (original_member, final_member))
    differences = {a.key: b.source for a, b in zip(first.units, last.units, strict=True) if a.source != b.source}
    require(bool(differences) and codec_instance.render(first, differences, codec.CONFIG) == final_member)
    archive = dw.DwPackArchive()
    with TemporaryFile() as computed:
        archive.rebuild(original, archive.inspect(original, PAC), {'member-00132': BytesIO(final_member)}, computed, PAC)
        require(computed.seek(0, 2) == output_size)
        for offset in range(0, output_size, BLOCK):
            checkpoint()
            size = min(BLOCK, output_size - offset)
            require(exact(computed, offset, size) == exact(target, offset, size))
    end = before.record+16
    return [(0, 0, before.record), (end, end, original_size-end)]


def write(item, original, target, destination, checkpoint):
    require(item['name'] == item['path'] == STORY and item['original'] == STOCK)
    old, new = item['original']['size'], item['output']['size']
    try:
        spans = verify(original, target, old, new, checkpoint)
    except (FormatError, GameAssetError, ValueError) as error:
        raise PatchError('invalid_outputs') from error
    result = encode(original, target, destination, old, new, spans, checkpoint)
    if (result['literal_bytes'] or result['original_sha256'] != STOCK['sha256']
            or result['output_sha256'] != item['output']['sha256']):
        raise PatchError('output_changed')
    return result
