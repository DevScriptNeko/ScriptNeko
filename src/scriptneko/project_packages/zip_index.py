"""Bound ZIP metadata before stdlib allocates its central-directory objects."""
import struct
from pathlib import Path

from .archive import PackageError, ZipPaths

_END = struct.Struct('<4s4H2LH')
_LOCATOR = struct.Struct('<4sLQL')
_ZIP64_END = struct.Struct('<4sQ2H2L4Q')
_CENTRAL = struct.Struct('<4s6H3L5H2L')


def _invalid(message):
    raise PackageError('invalid', message)


def _read(stream, size):
    raw = stream.read(size)
    if len(raw) != size:
        _invalid('Truncated ZIP metadata')
    return raw


def _zip64_member(stream, header):
    """Read only the bounded extra field when a member requires ZIP64 values."""
    uncompressed, compressed, offset, disk = header[9], header[8], header[16], header[13]
    sentinels = (uncompressed == 0xffffffff, compressed == 0xffffffff,
                 offset == 0xffffffff, disk == 0xffff)
    if not any(sentinels):
        return uncompressed, compressed, offset, disk
    extra = _read(stream, header[11])
    position, values = 0, None
    while position < len(extra):
        if len(extra) - position < 4:
            _invalid('Truncated ZIP extra field')
        kind, length = struct.unpack_from('<HH', extra, position)
        position += 4
        if length > len(extra) - position:
            _invalid('ZIP extra field exceeds its record')
        if kind == 1:
            if values is not None:
                _invalid('Duplicate ZIP64 member metadata')
            values = extra[position:position + length]
        position += length
    if values is None:
        _invalid('ZIP64 member metadata is missing')
    result, position = [uncompressed, compressed, offset, disk], 0
    for index, required in enumerate(sentinels):
        if required:
            width = 4 if index == 3 else 8
            if len(values) - position < width:
                _invalid('Truncated ZIP64 member values')
            result[index] = int.from_bytes(values[position:position + width], 'little')
            position += width
    return tuple(result)


def preflight_zip(path, limits):
    """Inspect EOCD/ZIP64 and walk the index with buffers of at most 65 KiB.

    The project format uses single-disk ZIPs without trailing data.
    ZIP64's fixed end record is supported by Python's reader;
    extensible end-record sectors are rejected rather than misinterpreted.
    Counts in the footer are checked against actual central-directory records,
    so an understated count cannot bypass the allocation bound.
    """
    path = Path(path)
    size = path.stat().st_size
    if size > limits.max_compressed_bytes:
        raise PackageError('too_large', 'Compressed package exceeds limits')
    with path.open('rb') as stream:
        stream.seek(max(0, size - (65535 + _END.size)))
        start = stream.tell()
        tail = stream.read(65535 + _END.size)
        relative = tail.rfind(b'PK\x05\x06')
        if relative < 0 or len(tail) - relative < _END.size:
            _invalid('ZIP end record is missing or truncated')
        end = _END.unpack_from(tail, relative)
        end_position = start + relative
        if end_position + _END.size + end[7] != size:
            _invalid('ZIP end record or comment exceeds its bounds')
        if end[1] != 0 or end[2] != 0 or end[3] != end[4]:
            _invalid('Multi-disk ZIP packages are unsupported')
        count, directory_size, directory_offset = end[4], end[5], end[6]
        directory_end = end_position
        locator_position = end_position - _LOCATOR.size
        if locator_position >= 0:
            stream.seek(locator_position)
            locator = _LOCATOR.unpack(_read(stream, _LOCATOR.size))
            if locator[0] == b'PK\x06\x07':
                if locator[1] != 0 or locator[3] != 1:
                    _invalid('Multi-disk ZIP64 packages are unsupported')
                position = locator[2]
                if position > locator_position - _ZIP64_END.size:
                    _invalid('ZIP64 locator is outside its record bounds')
                stream.seek(position)
                record = _ZIP64_END.unpack(_read(stream, _ZIP64_END.size))
                if (record[0] != b'PK\x06\x06' or record[1] != 44
                        or position + 12 + record[1] != locator_position):
                    _invalid('Unsupported or truncated ZIP64 end record')
                if record[4] != 0 or record[5] != 0 or record[6] != record[7]:
                    _invalid('Multi-disk ZIP64 packages are unsupported')
                count, directory_size, directory_offset = record[7], record[8], record[9]
                if (end[4] not in (count, 0xffff) or end[5] not in (directory_size, 0xffffffff)
                        or end[6] not in (directory_offset, 0xffffffff)):
                    _invalid('ZIP and ZIP64 directory declarations disagree')
                directory_end = position
            elif directory_size == 0xffffffff or directory_offset == 0xffffffff:
                _invalid('ZIP64 end record is missing')
        if count > limits.max_files or directory_size > limits.max_central_directory_bytes:
            raise PackageError('too_large', 'ZIP index exceeds package metadata limits')
        if directory_offset + directory_size != directory_end:
            _invalid('ZIP central directory is outside its declared bounds')
        if directory_size < count * _CENTRAL.size:
            _invalid('ZIP central directory count exceeds its record bytes')
        position, actual, expanded, compressed = directory_offset, 0, 0, 0
        names = ZipPaths(limits)
        while position < directory_end:
            if directory_end - position < _CENTRAL.size:
                _invalid('Truncated ZIP central directory record')
            stream.seek(position)
            header = _CENTRAL.unpack(_read(stream, _CENTRAL.size))
            length = _CENTRAL.size + header[10] + header[11] + header[12]
            if header[0] != b'PK\x01\x02' or header[10] == 0 or length > directory_end - position:
                _invalid('Invalid ZIP central directory record bounds')
            if header[10] > limits.max_path_bytes:
                raise PackageError('too_large', 'ZIP member path exceeds package byte limits')
            try:
                name = _read(stream, header[10]).decode('utf-8' if header[3] & 0x800 else 'cp437', 'strict')
            except UnicodeError as error:
                raise PackageError('invalid', 'ZIP member path has invalid text encoding') from error
            names.add(name)
            actual += 1
            if actual > limits.max_files:
                raise PackageError('too_large', 'ZIP member count exceeds package limits')
            raw_size, zipped_size, offset, disk = _zip64_member(stream, header)
            if disk != 0:
                _invalid('Multi-disk ZIP members are unsupported')
            if offset + 30 > directory_offset:
                _invalid('ZIP member points outside the local-file area')
            expanded, compressed = expanded + raw_size, compressed + zipped_size
            if expanded > limits.max_bytes or compressed > limits.max_compressed_bytes:
                raise PackageError('too_large', 'ZIP member inventory exceeds package byte limits')
            position += length
        if actual != count:
            _invalid('ZIP directory count differs from its records')

