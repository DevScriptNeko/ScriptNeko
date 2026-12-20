# SPDX-License-Identifier: GPL-3.0-only
"""Shared deterministic source-ZIP layout; no discovery, code load or publication."""
from io import BytesIO
import re
from zipfile import ZipFile, ZipInfo, ZIP_STORED

from .plugin_packages import safe_member

MAX_BYTES = 32 * 1024**2
SOURCE_FILE_LIMITS = {'vn_unity_container': 376}


def source_archive(identity, files):
    """Assemble explicitly selected source files using the host's source layout."""
    if type(identity) is not str or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', identity):
        raise ValueError('Invalid source package identity')
    if type(files) is not dict or not 1 <= len(files) <= SOURCE_FILE_LIMITS.get(identity, 256):
        raise ValueError('Invalid source package file count')
    safe_member(identity)
    total, seen = 0, set()
    for name, raw in files.items():
        safe_member(name)
        if type(raw) is not bytes or name.casefold() in seen:
            raise ValueError('Invalid or colliding source file')
        seen.add(name.casefold())
        total += len(raw)
        if total > MAX_BYTES:
            raise ValueError('Expanded source package exceeds32MiB')
    output = BytesIO()
    with ZipFile(output, 'w', compression=ZIP_STORED, allowZip64=False) as archive:
        for name, raw in files.items():
            entry = ZipInfo(identity + '/' + name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            entry.compress_type = ZIP_STORED
            archive.writestr(entry, raw)
    payload = output.getvalue()
    if len(payload) > MAX_BYTES:
        raise ValueError('Source ZIP exceeds32MiB')
    return payload
