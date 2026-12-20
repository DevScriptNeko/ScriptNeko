# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative issuer for the exact Answer Arcs English static translation recipe."""


from plugins.vn_ponscripter.answer_arcs_exact_menus import AnswerArcsExactMenus, VARIANT
from plugins.vn_ponscripter.counted_tail_bmp import CountedTailBMPCodec, VARIANT as BMP_VARIANT
from plugins.vn_ponscripter.nbz_archive import NSANBZArchiveCodec, NBZ_VARIANT
from scriptneko.sdk import FormatError, GameAssetError, RasterImageCodec
from .delta import ALGORITHM
from .delta_shifted_xor import encode, exact
from .errors import PatchError
from .reader import require

PROFILE = ('profile_umineko_answers_localization:windows-en-dialogue-graphics-and-exact-menus', '1.3.0')
SCRIPT = '0.utf'
STOCK = {
    SCRIPT: (12164323, '907444772a185a5084a109c2f130d06861087039373fcb73aaf08647080e0e1c'),
    'arc.nsa': (1351515669, '5b05ebe2ec198af857652061a1bfaa69e324d69f80c8f7cea9a0d794a8b4dbe4'),
    'arc1.nsa': (239785616, '5bcf22b0a2752174205cbd68c1117b1889942e9fe354bd06474984030a1e7a16'),
    'arc2.nsa': (1071819552, 'e6c3cf9d8b91c0203cf668ad6f164ef653d4ce8c30d8d30b7601855f3d3cdcd9'),
    'arc3.nsa': (116324712, '615db5ff7308456dbb7fddda5e371f789626b6e05487433632fcb74e11c87c6e'),
    'movie/umineko_op5.mpg': (109180932, 'e8187952fa16373eceff329f1e4ed643c82b40f9386e53f4eb0f959a35fc5f14'),
    'movie/umineko_op7.mpg': (100720644, 'bb9cc5d1f847b4a76f29b83d1ed0ee2ab59f4d630709c50db810e4eb485615c1'),
}
ARCHIVES = frozenset(name for name in STOCK if name.endswith('.nsa'))
STATIC = ARCHIVES | {SCRIPT}
NSA_CONFIG = {'variant': NBZ_VARIANT}
COUNTED = frozenset({'bmp/ber_sys/hinto_mode/back.bmp', 'bmp/ber_sys/input_mode/cha_btn_back.bmp'})
IMAGE_FORMATS = {'.png': 'png', '.jpg': 'jpeg', '.bmp': 'bmp'}
MAX_SCRIPT = 64 * 1024**2


def original_receipt(name):
    size, digest = STOCK[name]
    return {'size': size, 'sha256': digest}


def selected(profile, plan, outputs):
    if (profile.get('profile_id'), profile.get('version')) != PROFILE:
        return False
    require(tuple(profile.get('source_locales', ())) == ('en',), 'invalid_outputs')
    entries = plan['files']
    require(len(entries) == len(STOCK) and {row['name'] for row in entries} == STOCK.keys(), 'source_changed')
    for row in entries:
        name = row['name']
        receipt = original_receipt(name)
        require(row == {'name': name, 'path': name, **receipt}, 'source_changed')
        if name not in STATIC:
            require({key: outputs[name][key] for key in receipt} == receipt, 'invalid_outputs')
    return True


def script_spans(original, target, original_size, output_size, checkpoint):
    require(output_size <= MAX_SCRIPT, 'output_changed')
    codec = AnswerArcsExactMenus()
    checkpoint()
    initial = codec.parse(exact(original, 0, original_size), VARIANT)
    revised = codec.parse(exact(target, 0, output_size), VARIANT)
    new_text = {unit.key: unit.source for unit in revised.units}
    edits = {unit.key: new_text.get(unit.key, '') for unit in initial.units
             if unit.source != new_text.get(unit.key, '')}
    checkpoint()
    require(bool(edits) and codec.render(initial, edits, VARIANT) == revised.raw, 'output_changed')
    spans = []
    position = 0
    stock_offset = new_offset = len(initial.state.bom)
    if stock_offset:
        spans.append((0, 0, stock_offset))
    for key, start, end in initial.state.spans:
        if key not in edits:
            continue
        checkpoint()
        gap = len(initial.state.text[position:start].encode('utf-8'))
        if gap:
            spans.append((stock_offset, new_offset, gap))
        stock_offset += gap + len(initial.state.text[start:end].encode('utf-8'))
        new_offset += gap + len(edits[key].encode('utf-8'))
        position = end
    tail = original_size - stock_offset
    require(tail >= 0 and tail == output_size - new_offset, 'output_changed')
    if tail:
        spans.append((stock_offset, new_offset, tail))
    return spans


def read_image(archive, stream, member, codec, config):
    archive._require_supported(member)
    raw = b''.join(archive._plain_blocks(stream, member.state))
    return codec.decode(raw, config)


def image_rule(name, member):
    if name == 'arc.nsa' and member.name in COUNTED:
        return CountedTailBMPCodec(), {'variant': BMP_VARIANT}
    extension = '.' + member.name.rsplit('.', 1)[-1].casefold()
    require(extension in IMAGE_FORMATS and (name != 'arc2.nsa' or extension == '.png'), 'output_changed')
    return RasterImageCodec('vn_ponscripter:raster', version='1.0.0'), {'format': IMAGE_FORMATS[extension]}


def archive_spans(name, original, target, checkpoint):
    archive = NSANBZArchiveCodec()
    initial, revised = (archive.inspect(stream, NSA_CONFIG) for stream in (original, target))
    stock, changed = initial.state, revised.state
    require(stock.base == changed.base and len(initial.members) == len(revised.members), 'output_changed')
    normalized = bytearray(changed.metadata)
    ending = stock.size
    for before, after in zip(initial.members, revised.members, strict=True):
        checkpoint()
        old, new = before.state, after.state
        require((after.key, after.name, new.fields_at, new.method)
                == (before.key, before.name, old.fields_at, old.method), 'output_changed')
        if new == old:
            continue
        require(new.offset == ending and new.stored > 0 and new.offset + new.stored <= changed.size, 'output_changed')
        codec, config = image_rule(name, before)
        a = read_image(archive, original, before, codec, config)
        b = read_image(archive, target, after, codec, config)
        require(tuple((f.frame_id, f.width, f.height) for f in a.frames)
                == tuple((f.frame_id, f.width, f.height) for f in b.frames)
                and a.raw != b.raw, 'output_changed')
        if isinstance(codec, CountedTailBMPCodec):
            require(a.raw[:54] == b.raw[:54] and a.raw[-2:] == b.raw[-2:], 'output_changed')
        field = old.fields_at
        normalized[field:field+12] = stock.metadata[field:field+12]
        ending += new.stored
    require(normalized == stock.metadata and ending == changed.size and ending > stock.size, 'output_changed')
    return ((stock.base, stock.base, stock.size - stock.base),)


def write(item, original, target, destination, checkpoint=None, progress=None):
    check = checkpoint or (lambda: None)
    name = item['name']
    require(name == item['path'] and name in STATIC and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
    require(item['original'] == original_receipt(name), 'source_changed')
    stock_size, out_size = item['original']['size'], item['output']['size']
    try:
        if name == SCRIPT:
            spans = script_spans(original, target, stock_size, out_size, check)
        else:
            spans = archive_spans(name, original, target, check)
    except (FormatError, GameAssetError) as error:
        raise PatchError('output_changed') from error
    result = encode(original, target, destination, stock_size, out_size, spans, check)
    require(result['original_sha256'] == item['original']['sha256'], 'source_changed')
    require(not result['literal_bytes'] and result['output_sha256'] == item['output']['sha256'], 'output_changed')
    if progress:
        progress(out_size)
    return result
