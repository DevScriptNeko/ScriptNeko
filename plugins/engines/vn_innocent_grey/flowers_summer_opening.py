# SPDX-License-Identifier: GPL-3.0-only
"""Qualified single-member IGA movie for the pinned FLOWERS Summer edition."""
from collections.abc import Mapping

from scriptneko.sdk import ArchiveIndex, ArchiveMember
from .flowers_spring_opening import START, VIDEO_CODES, require
from .iga import IgaArchive, MASK, aliases, exact, length


ID = 'vn_innocent_grey:flowers-summer-opening'
FILE = 'video.iga'
SHA = '88142b42e8858f3c1282b5c4663b73fe6dac6b9367979ecabcc7e320b7b17b17'
MPEG_SHA = '4c09fd3b6ed6e8b7d8669dee396ada4f9c4743541f781ce46f7e56858a43433e'
SIZE = 151601186
HEADER = bytes.fromhex('494741307631858f02000000020000000d0101904a00090ddfe15ddbe1cf')
CONFIG = {'variant': 'flowers-summer-en-eleven-iga-opening-intervals-v2'}
EDITABLE = ((0, 592), (592, 762), (762, 790), (790, 808), (808, 927), (1039, 1200), (1200, 1600), (1713, 2043), (2234, 2625), (2625, 2845), (2845, 3240))
EXPANDED_CONFIG = {'variant': 'flowers-summer-en-seventeen-iga-opening-intervals-v3'}
EXPANDED_EDITABLE = ((0, 592), (592, 762), (762, 790), (790, 808), (808, 927), (927, 1039), (1039, 1200), (1200, 1600), (1600, 1713), (1713, 2043), (2043, 2126), (2154, 2181), (2181, 2209), (2209, 2234), (2234, 2625), (2625, 2845), (2845, 3240))
FRAME_COUNT = 3240


def compare_program(stock, prepared, check, *, editable=EDITABLE):
    """Compare the program stream outside the exact native picture slots."""
    original_video = bytearray()
    prepared_video = bytearray()
    require(stock.stat().st_size == prepared.stat().st_size == SIZE-len(HEADER), 'Summer MPEG size changed')
    with stock.open('rb') as before, prepared.open('rb') as after:
        for index in range((SIZE-len(HEADER))//2048):
            if index % 1024 == 0:
                check()
            old, new = exact(before, 2048), exact(after, 2048)
            require(old[:4] == START+b'\xba', 'Stock Summer MPEG pack header changed')
            cursor, preserved = 12, 0
            while cursor < 2048:
                require(cursor < 2042 and old[cursor:cursor+3] == START, 'Stock Summer MPEG packet header changed')
                packet = cursor+6
                end = packet + int.from_bytes(old[cursor+4:packet], 'big')
                require(packet < end <= 2048, 'Stock Summer MPEG packet extent changed')
                if old[cursor+3] == 0xe0:
                    payload = packet
                    while payload < end and old[payload] == 255:
                        payload += 1
                    require(payload < end, 'Stock Summer MPEG video packet has no start')
                    if old[payload]&0xc0 == 0x40:
                        payload += 2
                    require(payload < end, 'Stock Summer MPEG timing header is truncated')
                    mode = old[payload] >> 4
                    require(mode in (0,2,3) and (mode != 0 or old[payload] == 15), 'Unexpected Summer MPEG timing mode')
                    payload += {0:1,2:5,3:10}[mode]
                    require(payload < end, 'Stock Summer MPEG video packet is empty')
                    require(old[preserved:payload] == new[preserved:payload], 'Prepared Summer MPEG changed a packet header or non-video bytes')
                    original_video.extend(old[payload:end])
                    prepared_video.extend(new[payload:end])
                    preserved = end
                cursor = end
            require(old[preserved:] == new[preserved:], 'Prepared Summer MPEG changed a packet header or non-video bytes')
        require(before.read() == after.read() == START+b'\xb9', 'Prepared Summer MPEG changed the program trailer')
    bounds = [match.start() for match in VIDEO_CODES.finditer(original_video)]
    require(bounds and bounds == [match.start() for match in VIDEO_CODES.finditer(prepared_video)],
            'Prepared Summer MPEG changed native start-code positions')
    old, new = memoryview(original_video), memoryview(prepared_video)
    require(old[:bounds[0]] == new[:bounds[0]], 'Prepared Summer MPEG changed the leading stream bytes')
    count, changed = 0, False
    for start, end in zip(bounds, [*bounds[1:], len(old)], strict=True):
        if count % 128 == 0:
            check()
        code = old[start+3]
        require(code == new[start+3], 'Prepared Summer MPEG changed the native start codes')
        if code == 0 and any(lower <= count < upper for lower, upper in editable):
            require(int.from_bytes(old[start+4:start+8], 'big')>>3 == int.from_bytes(new[start+4:start+8], 'big')>>3,
                    'Prepared Summer MPEG changed picture type, temporal reference or VBV delay')
            changed |= old[start:end] != new[start:end]
        else:
            require(old[start:end] == new[start:end], 'Prepared Summer MPEG changed bytes outside its qualified pictures')
        count += code == 0
    require(count == FRAME_COUNT and changed, 'No qualified Summer picture changes found')


class FlowersSummerOpening:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.reader = IgaArchive(cancellation)

    def inspect(self, source, config):
        require(isinstance(config, Mapping) and dict(config) in (CONFIG, EXPANDED_CONFIG), 'Select the exact FLOWERS Summer movie source', 'config')
        require(length(source) == SIZE, 'The Summer IGA has a different native extent', 'variant')
        source.seek(0)
        prefix = exact(source, len(HEADER))
        require(prefix == HEADER, 'The Summer IGA directory does not match the stock entry', 'variant')
        return ArchiveIndex(self.codec_id, (ArchiveMember('opening', 'op.mpg', SIZE-len(HEADER)),), prefix)

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        require(fresh == index and index.state == HEADER, 'Native Summer IGA snapshot changed', 'snapshot')
        return fresh

    def read_member(self, source, index, key, output, config):
        fresh = self.checked(source, index, config)
        require(not aliases(source, output), 'Expected an independent output', 'stream')
        self.reader.transfer(source, len(HEADER), fresh.member(key).size, output, MASK)

    def rebuild(self, source, index, replacements, output, config):
        self.checked(source, index, config)
        require(not replacements, 'Use the validated prepared Summer opening path for edits', 'conflict')
        require(not aliases(source, output) and length(output) == 0, 'Expected an independent blank output', 'stream')
        self.reader.transfer(source, 0, SIZE, output)

    def verify_prepared(self, original, prepared, stock_mpeg, edited_mpeg, check, *, config=CONFIG):
        for native, path in ((original, stock_mpeg), (prepared, edited_mpeg)):
            index = self.inspect(native, config)
            with path.open('xb') as output:
                with_check = IgaArchive(cancellation=_Checkpoint(check))
                pin = with_check.transfer(native, len(HEADER), index.member('opening').size, output, MASK).hex()
            if native is original:
                require(pin == MPEG_SHA, 'Stock Summer MPEG does not match the pinned edition', 'source_changed')
        editable = EXPANDED_EDITABLE if config == EXPANDED_CONFIG else EDITABLE
        compare_program(stock_mpeg, edited_mpeg, check, editable=editable)


class _Checkpoint:
    def __init__(self, callback):
        self.check = callback
