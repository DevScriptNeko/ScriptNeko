# SPDX-License-Identifier: GPL-3.0-only
"""Stream Eliza TEX edits whose short stock file grows beyond four blocks."""

from gzip import GzipFile
from hashlib import sha256
from struct import Struct
from zlib import error

from scriptneko.game_patches.delta import BLOCK, CHUNK, _xor
from scriptneko.game_patches.errors import PatchError


ALGORITHM = 'sn-short-stock-large-growth-xor-gzip-v1'
MAGIC = b'SNLG\x01\r\n\x00'
HEADER = Struct('<8sII32s32s')
MAX_OUTPUT = 128 * 1024**2
MAX_WIRE = MAX_OUTPUT + 1024**2


def valid_sizes(original_size, output_size):
    return (type(original_size) is int and type(output_size) is int
            and 0 < original_size < BLOCK and 4 * BLOCK < output_size <= MAX_OUTPUT)


def stock_bytes(original, size):
    original.seek(0)
    data = original.read(size + 1)
    if len(data) != size:
        raise PatchError('source_changed')
    return data


def stock_window(stock, offset, width):
    begin = offset % len(stock)
    repeats = (begin + width + len(stock) - 1) // len(stock)
    return (stock * repeats)[begin:begin + width]


def encode(original, target, destination, *, original_size, output_size, checkpoint=lambda: None):
    if not valid_sizes(original_size, output_size) or target.seek(0, 2) != output_size:
        raise PatchError('invalid_outputs')
    stock = stock_bytes(original, original_size)
    stock_hash = sha256(stock).digest()
    target_hash = sha256()
    target.seek(0)
    for offset in range(0, output_size, CHUNK):
        checkpoint()
        width = min(CHUNK, output_size - offset)
        part = target.read(width)
        if len(part) != width:
            raise PatchError('output_changed')
        target_hash.update(part)
    if target.read(1):
        raise PatchError('output_changed')
    target.seek(0)
    written = sha256()
    destination.write(HEADER.pack(MAGIC, original_size, output_size, stock_hash, target_hash.digest()))
    with GzipFile(fileobj=destination, filename='', mode='wb', compresslevel=6, mtime=0) as writer:
        for offset in range(0, output_size, CHUNK):
            checkpoint()
            width = min(CHUNK, output_size - offset)
            part = target.read(width)
            if len(part) != width:
                raise PatchError('output_changed')
            written.update(part)
            writer.write(_xor(stock_window(stock, offset, width), part))
    if target.read(1) or written.digest() != target_hash.digest():
        raise PatchError('output_changed')
    return {'original_sha256': stock_hash.hex(), 'output_sha256': target_hash.hexdigest(),
            'stock_copy_bytes': 0, 'stock_xor_bytes': output_size, 'literal_bytes': 0}


def decode(original, payload, output, *, original_size, output_size, checkpoint=lambda: None):
    if not valid_sizes(original_size, output_size):
        raise PatchError('invalid_payload')
    header = payload.read(HEADER.size)
    if len(header) != HEADER.size:
        raise PatchError('invalid_payload')
    magic, before_size, after_size, stock_hash, target_hash = HEADER.unpack(header)
    if (magic, before_size, after_size) != (MAGIC, original_size, output_size):
        raise PatchError('invalid_payload')
    stock = stock_bytes(original, original_size)
    if sha256(stock).digest() != stock_hash:
        raise PatchError('source_changed')
    actual = sha256()
    try:
        with GzipFile(fileobj=payload, mode='rb') as reader:
            for offset in range(0, output_size, CHUNK):
                checkpoint()
                width = min(CHUNK, output_size - offset)
                residual = reader.read(width)
                if len(residual) != width:
                    raise PatchError('invalid_payload')
                part = _xor(stock_window(stock, offset, width), residual)
                if output.write(part) != width:
                    raise PatchError('invalid_payload')
                actual.update(part)
            if reader.read(1) or actual.digest() != target_hash:
                raise PatchError('invalid_payload')
    except (OSError, EOFError, error) as failure:
        raise PatchError('invalid_payload') from failure
    return {'size': output_size, 'sha256': actual.hexdigest()}
