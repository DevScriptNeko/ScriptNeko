# SPDX-License-Identifier: GPL-3.0-only
"""Exact stock-relative XP3 preparation for optional Kunado 1.6 OFL fonts."""

from dataclasses import dataclass
from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
from struct import pack
from zlib import adler32, compress

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, MAGIC, XP3ArchiveCodec, _chunk, _size
from plugins.vn_kirikiri.kunado_named_display import NativeDisplayNamePackage
from scriptneko.game_patches.delta import BLOCK, CHUNK, MAGIC as DELTA_MAGIC, _xor
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.errors import PatchError

STOCK = 'db8ce0984a1e4302a87e5c78af61ad0e51165dc6568dac5a8b432afa974e8ced'
SIZE = 2140255315
COUNT = 16392
PROFILE = ('profile_kunado_speakers:windows-1934910-en-native-ui-wmv-ofl-fonts-v5', '1.6.0')
TITLE_PROFILE = ('profile_kunado_speakers:windows-1934910-en-music-and-route-titles-v6', '1.7.0')
PREFIX = 'scriptneko-kunado-ofl/'
FIRST = 'scenario/other/first.ks'
LOADER = 'system/Override.tjs'
RELEASED_SCOPE = {'variant': CHAIN_VARIANT}
MAX_EDITOR_APPEND = 32 * 1024**2
FONTS = {
    'NekoKunadoSans-Medium.ttf': (5765292, '0933202e646eec4fd505f0f26c9c4ea94beaaab595133dc049e090830cdd992c'),
    'NekoKunadoSerif-Regular.ttf': (8082852, '2d8647fe0f20c416574ac3bfe1c6000da40422e3565c672770decbdda7444dd1'),
    'OFL.txt': (18178, 'dff5821646852e6ebb660da00584551d294584057c15e680732804a0fadac49a'),
}
NATIVE_ADDED = {name: 'font/' + (name if name != 'OFL.txt' else 'scriptneko-kunado-ofl.txt') for name in FONTS}
SCRIPT_PINS = {
    FIRST: ('e6862a27f70d13d14d35a10bd0085885c01b3217cc19a7b6c00922a7c3095fb9',
            '7a93de518265bb55f3fb047090e173b61063ce564f1a85c2c78231f3ef02cebc'),
    LOADER: ('dfbc487dd9b4bba21c366aa888a7a669b02e87104ac61a92629f2569f7c9330a',
             'c90aceae10529bf725e612eb5aefcc18dba67e14e78a6a99f3b7287fb7c08a52'),
}


def require(condition, code='invalid_outputs'):
    if not condition:
        raise PatchError(code)


def stamp(raw):
    return len(raw), sha256(raw).hexdigest()


def selected_uploads(profile, locale, rows):
    selected = {}
    unrelated = []
    for row in rows:
        path = row['path']
        if not path.casefold().startswith(PREFIX):
            unrelated.append(row)
            continue
        name = path[len(PREFIX):]
        require(path == PREFIX + name and path.startswith(PREFIX) and name in FONTS
                and name not in selected and (row['size'], row['sha256']) == FONTS[name])
        selected[name] = row
    if selected:
        require((profile.get('profile_id'), profile.get('version')) in (PROFILE, TITLE_PROFILE)
                and profile.get('source_locales') in (['en'], ('en',)) and locale == 'pl')
        require(selected.keys() == FONTS.keys())
    return selected, unrelated


def donor_payloads(provided):
    require(provided.keys() == FONTS.keys())
    for name, expected in FONTS.items():
        blob = provided[name]
        require(type(blob) is bytes and stamp(blob) == expected, 'source_changed')
    return [provided[name] for name in FONTS]


def patch_scripts(member, raw):
    before, after = SCRIPT_PINS[member]
    require(sha256(raw).hexdigest() == before, 'source_changed')
    edited = raw
    if member == FIRST:
        for setting, old, new in (
                ('langFontFace', 'Noto Sans JP Medium', 'Neko Kunado Sans Medium'),
                ('langUiFontFace', 'Noto Serif JP', 'Neko Kunado Serif')):
            template = '@eval exp="tf.' + setting + ' = \'{}\'" cond="tf.lang == 1"'
            old_line, new_line = (template.format(value).encode('utf-16-le') for value in (old, new))
            require(edited.count(old_line) == 1)
            edited = edited.replace(old_line, new_line, 1)
    else:
        old_line = b'"NotoSerifSC-Regular.otf"'
        require(raw.count(old_line) == 1 and b'System.addFont("font/"+loadFontFiles[i], true);' in raw)
        extra = b''.join(b',\r\n\t"' + name.encode('ascii') + b'"' for name in FONTS if name.endswith('.ttf'))
        edited = raw.replace(old_line, old_line + extra, 1)
    require(sha256(edited).hexdigest() == after)
    return edited


def file_chunk(name, offset, body):
    encoded = name.encode('utf-16-le')
    count = len(body)
    return _chunk(b'File', _chunk(b'info', pack('<IQQH', 0, count, count, len(encoded) // 2) + encoded)
                  + _chunk(b'segm', pack('<IQQQ', 0, offset, count, count))
                  + _chunk(b'adlr', pack('<I', adler32(body))))


def no_member_collision(records):
    names = [record.name.casefold() for record in records]
    require(len(names) == len(set(names)) and not set(names).intersection(
        name.casefold() for name in NATIVE_ADDED.values()), 'member_name')


def stable_members(codec, original, exported, checkpoint):
    old = codec.inspect(original, RELEASED_SCOPE)
    changed = codec.inspect(exported, RELEASED_SCOPE)
    require(old.state.size == SIZE and len(old.members) == len(changed.members) == COUNT
            and not old.state.unknown and not changed.state.unknown)
    require([(b.flag, len(b.chunks)) for b in old.state.blocks] == [(0x80, 0), (1, COUNT)]
            == [(b.flag, len(b.chunks)) for b in changed.state.blocks])
    no_member_collision(changed.state.records)
    if exported is not original:
        digest = sha256()
        for pos in range(0, SIZE, CHUNK):
            checkpoint()
            taken = min(CHUNK, SIZE - pos)
            baseline = exact(original, pos, taken)
            intermediate = exact(exported, pos, taken)
            require(baseline == intermediate if pos else baseline[:11] == intermediate[:11]
                    and baseline[19:] == intermediate[19:], 'output_changed')
            digest.update(baseline)
        require(digest.hexdigest() == STOCK, 'source_changed')
    else:
        require(hash_stream(original, SIZE, checkpoint) == STOCK, 'source_changed')
    return old, changed


def validate_normal_edits(codec, original, exported, old, edited, checkpoint):
    current = SIZE
    modified = []
    checker = NativeDisplayNamePackage()
    for before, after in zip(old.members, edited.members, strict=True):
        require(before.name == after.name)
        if before.state.raw == after.state.raw:
            continue
        checkpoint()
        require(after.name not in SCRIPT_PINS and len(after.state.segments) == 1)
        segment, = after.state.segments
        require(segment.offset == current and segment.method == 0 and segment.stored == after.size)
        require(current + after.size <= SIZE + MAX_EDITOR_APPEND)
        source, target = BytesIO(), BytesIO()
        codec.read_member(original, old, before.key, source, RELEASED_SCOPE)
        codec.read_member(exported, edited, after.key, target, RELEASED_SCOPE)
        script, image = checker.text_format(after.name), checker.image_format(after.name)
        if script is not None:
            checker.text_edit(source.getvalue(), target.getvalue(), *script)
        else:
            require(image is not None)
            checker.image_edit(source.getvalue(), target.getvalue(), *image)
        require(after.state.raw == file_chunk(after.name, current, target.getvalue()))
        current += after.size
        modified.append(after.name)
    require(current == (edited.state.blocks[0].offset if modified else edited.state.size))
    return current, modified


@dataclass(frozen=True)
class Proposal:
    header: bytes
    append_start: int
    aliases: tuple
    donors: tuple
    directory: bytes
    normal_edits: tuple
    normal_append_sha256: str

    @property
    def donor_start(self):
        return self.append_start + sum(map(len, self.aliases))

    @property
    def index_start(self):
        return self.donor_start + sum(map(len, self.donors))

    @property
    def output_size(self):
        return self.index_start + len(self.directory)


class PreparedView:
    """Present the append layout without holding a second full archive on disk."""

    def __init__(self, exported, proposal):
        self.exported = exported
        self.proposal = proposal
        self.offset = 0
        blocks = (*proposal.aliases, *proposal.donors, proposal.directory)
        cursor = proposal.append_start
        self.blocks = []
        for block in blocks:
            self.blocks.append((cursor, cursor + len(block), block))
            cursor += len(block)
        require(cursor == proposal.output_size)

    def tell(self):
        return self.offset

    def seek(self, offset, whence=0):
        require(whence in (0, 1, 2))
        position = offset + (0, self.offset, self.proposal.output_size)[whence]
        require(position >= 0)
        self.offset = position
        return position

    def read(self, width):
        require(0 <= width <= MAX_EDITOR_APPEND)
        endpoint = min(self.offset + width, self.proposal.output_size)
        if endpoint <= self.offset:
            return b''
        first = len(self.proposal.header)
        start = self.offset
        data = []
        if start < first:
            stop = min(first, endpoint)
            data.append(self.proposal.header[start:stop])
            start = stop
        if start < endpoint and start < self.proposal.append_start:
            stop = min(self.proposal.append_start, endpoint)
            self.exported.seek(start)
            block = self.exported.read(stop - start)
            require(len(block) == stop - start, 'output_changed')
            data.append(block)
            start = stop
        for begin, end, block in self.blocks:
            if start < end and endpoint > begin:
                data.append(block[max(start - begin, 0):endpoint - begin])
        self.offset = endpoint
        return b''.join(data)


def prepare(original, exported, donor, checkpoint=lambda: None):
    donors = donor_payloads(donor)
    codec = XP3ArchiveCodec(cancellation=None)
    old, edited = stable_members(codec, original, exported, checkpoint)
    append_start, ordinary = validate_normal_edits(codec, original, exported, old, edited, checkpoint)
    members = {member.name: member for member in edited.members}
    positions = append_start
    replacements, aliases = {}, []
    for name in SCRIPT_PINS:
        entry = members[name]
        output = BytesIO()
        codec.read_member(exported, edited, entry.key, output, RELEASED_SCOPE)
        body = patch_scripts(name, output.getvalue())
        replacements[entry.key] = file_chunk(name, positions, body)
        aliases.append(body)
        positions += len(body)
    records = [replacements.get(member.key, member.state.raw) for member in edited.members]
    for name, body in zip(NATIVE_ADDED.values(), donors, strict=True):
        records.append(file_chunk(name, positions, body))
        positions += len(body)
    expanded = b''.join(records)
    packed = compress(expanded)
    require(len(expanded) <= 32 * 1024**2)
    # Preserve the original writer's empty forwarding block and compressed
    # directory. The new entries come after all 16,392 original ordinals.
    directory = b'\x80' + pack('<QQ', 0, positions + 17) + b'\x01' + pack('<QQ', len(packed), len(expanded)) + packed
    normal = exact(exported, SIZE, append_start - SIZE)
    return Proposal(MAGIC + pack('<Q', positions), append_start, tuple(aliases), tuple(donors), directory,
                    tuple(ordinary), sha256(normal).hexdigest())


def hash_stream(source, width, checkpoint):
    digest = sha256()
    for position in range(0, width, CHUNK):
        checkpoint()
        digest.update(exact(source, position, min(CHUNK, width - position)))
    return digest.hexdigest()


def materialize(exported, destination, proposal, checkpoint=lambda: None):
    """Write the prepared archive to an owned destination in bounded chunks."""
    normal = exact(exported, SIZE, proposal.append_start - SIZE)
    require(sha256(normal).hexdigest() == proposal.normal_append_sha256, 'output_changed')
    destination.write(proposal.header)
    for position in range(len(proposal.header), SIZE, CHUNK):
        checkpoint()
        destination.write(exact(exported, position, min(CHUNK, SIZE - position)))
    destination.write(normal)
    for block in (*proposal.aliases, *proposal.donors, proposal.directory):
        for position in range(0, len(block), CHUNK):
            checkpoint()
            destination.write(block[position:position + CHUNK])
    require(destination.tell() == proposal.output_size, 'output_changed')


def write_delta(original, target, output, proposal, checkpoint=lambda: None):
    """A commands contain exactly the two pinned public faces and four licence notices."""
    require(_size(original) == SIZE and _size(target) == proposal.output_size, 'source_changed')
    require(sha256(exact(target, SIZE, proposal.append_start - SIZE)).hexdigest() == proposal.normal_append_sha256
            and exact(target, proposal.append_start, proposal.donor_start - proposal.append_start) == b''.join(proposal.aliases)
            and exact(target, proposal.index_start, len(proposal.directory)) == proposal.directory, 'output_changed')
    target_hash, stock_hash = sha256(), sha256()
    position = copied = xor_bytes = public = 0
    with GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0, filename='') as wire:
        wire.write(DELTA_MAGIC + pack('<QQ', SIZE, proposal.output_size))

        def stock_section(stop, stock_index=None):
            nonlocal position, copied, xor_bytes
            origin = position
            while position < stop:
                checkpoint()
                width = min(BLOCK, stop - position) if stop - position >= 2 * BLOCK else stop - position
                require(width >= BLOCK)
                after = exact(target, position, width)
                target_hash.update(after)
                anchor = min(position if stock_index is None else stock_index + position - origin, SIZE - width)
                before = exact(original, anchor, width)
                if position < SIZE:
                    covered = min(width, SIZE - position)
                    original_prefix = before[:covered] if anchor == position else exact(original, position, covered)
                    stock_hash.update(original_prefix)
                    require((position == 0 and after[:19] == proposal.header
                             and original_prefix[19:] == after[19:covered]) or (
                                 position != 0 and original_prefix == after[:covered]), 'output_changed')
                if before == after and width == BLOCK:
                    wire.write(b'C' + pack('<QI', anchor, width))
                    copied += width
                else:
                    wire.write(b'X' + pack('<QI', anchor, width) + _xor(before, after))
                    xor_bytes += width
                position += width

        stock_section(proposal.donor_start)
        require(stock_hash.hexdigest() == STOCK, 'source_changed')
        for donor in proposal.donors:
            for offset in range(0, len(donor), CHUNK):
                checkpoint()
                part = donor[offset:offset + CHUNK]
                require(exact(target, position, len(part)) == part, 'output_changed')
                wire.write(b'A' + pack('<I', len(part)) + part)
                target_hash.update(part)
                position += len(part)
                public += len(part)
        require(position == proposal.index_start)
        stock_section(proposal.output_size, 2139933037)
        wire.write(b'E')
    return {'original_sha256': stock_hash.hexdigest(), 'output_sha256': target_hash.hexdigest(),
            'stock_copy_bytes': copied, 'stock_xor_bytes': xor_bytes, 'licensed_add_bytes': public}
