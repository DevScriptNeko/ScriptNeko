# SPDX-License-Identifier: GPL-3.0-only
"""Apply the exact Polish speaker-label fallback selected by the If Found recipe."""

from contextlib import ExitStack, contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory

from .game_patch_if_found_hdr import ASSET, CODEC, CONFIG, PROVIDER, STOCK, bind, digest, require
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_patches.reader import hash_stream


PROFILE = ('profile_if_found_native:windows-steam-1041920-polish-speaker-labels', '1.5.0')
CARRIER_LIMIT = 64 * 1024**2
FONT_PATH_ID, DONOR_PATH_ID, FONT_CLASS = 467, 463, 128
FONT_BEFORE = 'b73d2014fc9821b9ec34a31815d8ec07f0c74f661af4966ba267315149a924d1'
FONT_AFTER = '6da3c8a13a20ccd0a99748a152261e9ac6da3ae7e609deb9083e256dac97898e'
FONT_DONOR = '1fa4c647792102347b16c636a0f89946cdd4cb4288f364bb45ef6739d50c6420'
FIELD = 'if_found_font_copy_ranges'


def wire(names, refs):
    return (pack('<i', len(names)) + b''.join(pack('<i', len(n)) + n + b'\0'*(-len(n)%4) for n in names)
            + pack('<i', len(refs)) + b''.join(pack('<iq', 0, ref) for ref in refs))


BEFORE = wire((b'Amaranth',), (466, 458, 461))
AFTER = wire((b'Amaranth', b'Noto Sans'), (466, 458, 461, DONOR_PATH_ID))


def paired_record(raw):
    require(sha256(raw).hexdigest() == FONT_BEFORE and raw.count(BEFORE) == 1,
            'If Found speaker-label font already changed or differs from this edition', 'conflict')
    changed = raw.replace(BEFORE, AFTER, 1)
    require(sha256(changed).hexdigest() == FONT_AFTER,
            'If Found paired font fields differ from the qualified afterimage', 'conflict')
    return changed


def native_members(index):
    result = {m.state.path_id: m for m in index.members}
    require(len(result) == len(index.members), 'Colliding If Found native object ids', 'conflict')
    return result


def read_member(codec, stream, index, member):
    return codec.read(stream, index.state.data_offset + member.state.relative_offset, member.size)


def copy_ranges(codec, stock, after, index, fresh, check):
    before, later = native_members(index), native_members(fresh)
    require(before.keys() == later.keys() and tuple(before) == tuple(later),
            'If Found font patch changed native membership', 'conflict')
    shared = []
    for identifier, old in before.items():
        check()
        new = later[identifier]
        require(old.state.class_id == new.state.class_id,
                'If Found font patch changed native object class', 'conflict')
        if old.size == new.size and old.size and read_member(codec, stock, index, old) == read_member(codec, after, fresh, new):
            shared.append((index.state.data_offset + old.state.relative_offset,
                           fresh.state.data_offset + new.state.relative_offset, new.size))
    require(shared, 'If Found font patch has no qualified original spans', 'conflict')
    combined = []
    for source, destination, count in sorted(shared, key=lambda row: row[1]):
        if combined:
            first, start, size = combined[-1]
            gap = destination - start - size
            if source-first == destination-start and 0 <= gap <= 16:
                if codec.read(stock,first+size,gap) == codec.read(after,start+size,gap):
                    combined[-1] = first, start, destination-start+count
                    continue
        combined.append((source, destination, count))
    return tuple(combined)


def rebuild_pair(codec, stock, native, destination, check):
    index = codec.inspect(native, CONFIG)
    before = native_members(index)
    require({FONT_PATH_ID, DONOR_PATH_ID} <= before.keys() and len(before) == 839,
            'If Found paired font requires the reviewed resource archive', 'conflict')
    font, donor = before[FONT_PATH_ID], before[DONOR_PATH_ID]
    require(font.state.class_id == donor.state.class_id == FONT_CLASS
            and sha256(read_member(codec,native,index,donor)).hexdigest() == FONT_DONOR,
            'If Found font donor differs from the installed Noto Sans record', 'conflict')
    changed = paired_record(read_member(codec,native,index,font))
    with destination.open('xb') as stream:
        codec.rebuild(native,index,{font.key:BytesIO(changed)},stream,CONFIG)
    with destination.open('rb') as after:
        fresh = codec.inspect(after,CONFIG)
        new = native_members(fresh)
        require(new.keys()==before.keys() and read_member(codec,after,fresh,new[FONT_PATH_ID])==changed,
                'If Found paired font failed native readback', 'readback')
        for identifier, member in before.items():
            check()
            if identifier != FONT_PATH_ID:
                require(read_member(codec,native,index,member) == read_member(codec,after,fresh,new[identifier]),
                        'If Found paired font touched another native object', 'readback')
        ranges = copy_ranges(codec,stock,after,codec.inspect(stock,CONFIG),fresh,check)
        after.seek(0)
        return hash_stream(after,CARRIER_LIMIT,checkpoint=check), ranges


def selected(profile, locale, plan):
    if (profile.get('profile_id'),profile.get('version')) != PROFILE:
        return None
    require(locale == 'pl', 'If Found speaker-label recipe requires a Polish target', 'lineage')
    pins = [item for item in plan['files'] if item['name'] == ASSET]
    require(len(pins) == 1 and pins[0]['path'] == ASSET and pins[0]['sha256'] == STOCK[ASSET],
            'If Found Polish fonts require the original resources carrier', 'lineage')
    return pins[0]


@contextmanager
def prepare_after(existing, runtime, profile, locale, plan, originals, room, check):
    with existing as (outputs, extras):
        pin = selected(profile,locale,plan)
        if pin is None:
            yield outputs, extras
            return
        rows = [row for row in outputs if row['name'] == ASSET]
        require(len(rows) == 1 and ASSET in originals and FIELD not in rows[0],
                'If Found Polish font export carrier missing or claimed twice', 'lineage')
        row = rows[0]
        with TemporaryDirectory(dir=room,prefix='iffound-font-') as root, ExitStack() as stack:
            original = bind(stack,originals[ASSET])
            native = bind(stack,row['path'])
            digest(original,pin,CARRIER_LIMIT,check)
            digest(native,row,CARRIER_LIMIT,check)
            destination = Path(root) / 'resources.assets'
            with runtime.plugins.operation(PROVIDER,invocation=_scope()) as plugin:
                codec = plugin.archive_codecs[CODEC]
                require(codec.version == '1.0.0', 'The qualified If Found native codec is unavailable', 'lineage')
                info, ranges = rebuild_pair(codec,original,native,destination,check)
            output = {**row, **info, 'path': destination, FIELD: ranges}
            yield [output if old is row else old for old in outputs], extras
