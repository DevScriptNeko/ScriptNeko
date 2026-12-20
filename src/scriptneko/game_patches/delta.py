"""Versioned, bounded copy/literal delta; no plugin code at the recipient.

Original block anchors let shifted unchanged data be reused. Version 2 also
compresses bounded XOR residuals: re-keying an archive with a repeated mask no
longer makes every retained member a literal. This is a byte transform, not an
archive parser, and requires no plugins on the recipient's computer.

Scanning and residual probes have explicit budgets; unrelated replacements
fall back to literals. Memory is bounded independently of target contents.
"""
import gzip
from hashlib import sha256
import struct
import zlib

from .errors import PatchError

LEGACY_ALGORITHM = 'sn-block-delta-gzip-v1'
ALGORITHM = 'sn-block-delta-gzip-v2'
ALGORITHMS = (LEGACY_ALGORITHM, ALGORITHM)
LEGACY_MAGIC = b'SNDP\x01\r\n\x00'
MAGIC = b'SNDP\x02\r\n\x00'
BLOCK = 64 * 1024
CHUNK = 1024 * 1024
MAX_BYTES = 16 * 1024**3
SCAN_BUDGET = 64 * 1024**2
COMPARE_BUDGET = 64 * 1024**2
SAMPLE = 16 * 1024


def _check(callback):
    if callback:
        callback()


def _read(stream, count):
    raw = stream.read(count)
    if len(raw) != count:
        raise PatchError('invalid_payload')
    return raw


class _CheckedReader:
    """Keep gzip's internal member/trailer reads cooperatively cancellable."""

    def __init__(self, stream, checkpoint):
        self.stream, self.checkpoint = stream, checkpoint

    def read(self, count=-1):
        _check(self.checkpoint)
        return self.stream.read(count)

    def seek(self, *args):
        _check(self.checkpoint)
        return self.stream.seek(*args)


def _xor(left, right):
    """Linear, bounded native-code XOR; never a Python loop over archive bytes."""
    return (int.from_bytes(left, 'little') ^ int.from_bytes(right, 'little')).to_bytes(len(left), 'little')


def _worth_residual(original, target):
    # Three separated samples avoid making a decision solely from an archive
    # header or a long zero-filled prefix. Only one probe per source BLOCK is
    # allowed by encode, so adversarial data cannot demand per-byte deflates.
    length = len(target)
    offsets = (0, (length - SAMPLE) // 2, length - SAMPLE)
    for offset in offsets:
        before, after = original[offset:offset + SAMPLE], target[offset:offset + SAMPLE]
        if len(zlib.compress(_xor(before, after), 1)) + 32 >= len(zlib.compress(after, 1)) * .75:
            return False
    return True


def encode(original, target, output, *, original_size, output_size, checkpoint=None, progress=None):
    if not 0 <= original_size <= MAX_BYTES or not 0 <= output_size <= MAX_BYTES:
        raise PatchError('limit')
    anchors, baseline, size = {}, sha256(), 0
    while block := original.read(BLOCK):
        _check(checkpoint)
        if len(block) == BLOCK:
            offsets = anchors.setdefault(block[:16], [])
            if len(offsets) < 4:
                offsets.append(size)
        baseline.update(block)
        size += len(block)
        if size > original_size:
            raise PatchError('source_changed')
    if size != original_size:
        raise PatchError('source_changed')
    following, received, scanned, compared = sha256(), 0, 0, 0
    literal = bytearray()
    with gzip.GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0, filename='') as compressed:
        compressed.write(MAGIC + struct.pack('<QQ', original_size, output_size))

        def flush():
            if literal:
                compressed.write(b'A' + struct.pack('<I', len(literal)))
                compressed.write(literal)
                literal.clear()

        buffer, eof, position, consumed, next_probe = b'', False, 0, 0, 0
        while not eof or position < len(buffer):
            _check(checkpoint)
            if not eof and len(buffer) - position < BLOCK:
                data = target.read(CHUNK)
                buffer = buffer[position:] + data
                position = 0
                received += len(data)
                if received > output_size:
                    raise PatchError('output_changed')
                following.update(data)
                eof = not data
                if progress:
                    progress(received)
            if position >= len(buffer):
                continue
            copied = False
            for offset in anchors.get(buffer[position:position + 16], ()):
                length = min(BLOCK, original_size - offset)
                if len(buffer) - position < length:
                    continue
                original.seek(offset)
                if original.read(length) == buffer[position:position + length]:
                    flush()
                    compressed.write(b'C' + struct.pack('<QI', offset, length))
                    position += length
                    consumed += length
                    copied = True
                    break
                # A repeated 16-byte anchor can otherwise make each scanned
                # byte demand four failed BLOCK-sized reads. Successful
                # copies already cost O(output); budget failed comparisons
                # separately so large unchanged files keep their anchors.
                compared += length
            if not copied and consumed >= next_probe:
                next_probe = consumed + BLOCK
                length = min(CHUNK, len(buffer) - position, original_size - consumed)
                if length >= BLOCK:
                    original.seek(consumed)
                    before = _read(original, length)
                    after = buffer[position:position + length]
                    if _worth_residual(before, after):
                        flush()
                        compressed.write(b'X' + struct.pack('<QI', consumed, length))
                        compressed.write(_xor(before, after))
                        position += length
                        consumed += length
                        copied = True
            # After either global scan budget is exhausted, a failed probe
            # advances by a chunk instead of a byte. Each new chunk still
            # gets at most four anchor reads and one residual probe. A changed
            # or encrypted prefix must not disable cheap reuse of the rest.
            if not copied and (scanned >= SCAN_BUDGET or compared >= COMPARE_BUDGET):
                length = min(CHUNK - len(literal), len(buffer) - position)
                literal.extend(buffer[position:position + length])
                position += length
                consumed += length
                flush()
                continue
            if not copied:
                literal.append(buffer[position])
                position += 1
                consumed += 1
                scanned += 1
                if len(literal) >= CHUNK:
                    flush()
        flush()
        compressed.write(b'E')
    if received != output_size:
        raise PatchError('output_changed')
    return {'original_sha256': baseline.hexdigest(), 'output_sha256': following.hexdigest()}


def decode(original, payload, output, *, original_size, output_size, algorithm=None, checkpoint=None, progress=None):
    if not 0 <= original_size <= MAX_BYTES or not 0 <= output_size <= MAX_BYTES:
        raise PatchError('limit')
    if algorithm is not None and algorithm not in ALGORITHMS:
        raise PatchError('invalid_payload')
    written, digest, commands = 0, sha256(), 0
    try:
        source = _CheckedReader(payload, checkpoint) if checkpoint else payload
        with gzip.GzipFile(fileobj=source, mode='rb') as compressed:
            magic = _read(compressed, 8)
            expected_magic = LEGACY_MAGIC if algorithm == LEGACY_ALGORITHM else MAGIC
            if (magic not in (LEGACY_MAGIC, MAGIC) or (algorithm is not None and magic != expected_magic)
                    or _read(compressed, 16) != struct.pack('<QQ', original_size, output_size)):
                raise PatchError('invalid_payload')
            while True:
                _check(checkpoint)
                opcode = _read(compressed, 1)
                if opcode == b'E':
                    if written != output_size or compressed.read(1):
                        raise PatchError('invalid_payload')
                    break
                commands += 1
                # A valid encoder emits at least BLOCK-sized copies or XOR
                # residuals; between them there
                # is at most one literal run plus its bounded chunk splits.
                # Do not let a tiny compressed payload demand billions of
                # single-byte seeks into the selected game file.
                if commands > 2 * (output_size // BLOCK + 1) + output_size // CHUNK + 3:
                    raise PatchError('invalid_payload')
                if opcode == b'C' or (opcode == b'X' and magic == MAGIC):
                    offset, length = struct.unpack('<QI', _read(compressed, 12))
                    if (not (length == BLOCK if opcode == b'C' else BLOCK <= length <= CHUNK)
                            or offset + length > original_size or written + length > output_size):
                        raise PatchError('invalid_payload')
                    original.seek(offset)
                    data = _read(original, length)
                    if opcode == b'X':
                        data = _xor(data, _read(compressed, length))
                elif opcode == b'A':
                    length, = struct.unpack('<I', _read(compressed, 4))
                    if not 0 < length <= CHUNK + BLOCK:
                        raise PatchError('invalid_payload')
                    data = _read(compressed, length)
                else:
                    raise PatchError('invalid_payload')
                written += len(data)
                if written > output_size:
                    raise PatchError('invalid_payload')
                output.write(data)
                digest.update(data)
                if progress:
                    progress(written)
    except (OSError, EOFError, struct.error, zlib.error) as error:
        raise PatchError('invalid_payload') from error
    return {'size': written, 'sha256': digest.hexdigest()}
