"""Portable root-post ZIPs, streamed from bounded SQLite BLOBs into a spool."""

from hashlib import sha256
from tempfile import SpooledTemporaryFile
import unicodedata
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from scriptneko.services.edits import EditError


def archive_name(filename, identity, used):
    """Flat, portable names; ordered attachment IDs make collisions deterministic."""
    def fit(value, limit):
        return value.encode('utf-8')[:limit].decode('utf-8', errors='ignore')

    name = ''.join('_' if char in '/\\:<>"|?*' or unicodedata.category(char) in {'Cc', 'Cf'} else char
                   for char in unicodedata.normalize('NFC', filename)).strip(' .')
    name = name or f'attachment-{identity}'
    device = name.split('.', 1)[0].rstrip(' ').upper()
    if device in {'CON', 'PRN', 'AUX', 'NUL'} or device in {
        prefix + suffix for prefix in ('COM', 'LPT') for suffix in '123456789¹²³'
    }:
        name = '_' + name
    dot = name.rfind('.')
    stem, extension = (name[:dot], name[dot:]) if dot > 0 else (name, '')
    if len(extension.encode('utf-8')) >= 160:
        stem, extension = name, ''
    extension_bytes = len(extension.encode('utf-8'))
    candidate, number = fit(stem, 180 - extension_bytes).rstrip(' .') + extension, 1
    while candidate.casefold() in used:
        number += 1
        suffix = f' ({number})'
        # Keep normal extensions and complete Unicode code points within 180 bytes.
        candidate = fit(stem, 180 - len(suffix) - extension_bytes).rstrip(' .') + suffix + extension
    used.add(candidate.casefold())
    return candidate


class TaskAttachmentArchive:
    def __init__(self, *, spool_bytes=1024 * 1024):
        self.spool_bytes = spool_bytes

    def build(self, files, open_content, *, max_files, max_file_bytes, max_bytes):
        if not files:
            raise EditError('not_found', 'The task post has no attachments')
        if len(files) > max_files or sum(item['size'] for item in files) > max_bytes:
            raise EditError('too_large', 'Task attachment archive exceeds limit')
        if any(not 0 < item['size'] <= max_file_bytes for item in files):
            raise EditError('too_large', 'Task attachment archive file exceeds limit')
        try:
            spool = SpooledTemporaryFile(max_size=self.spool_bytes, mode='w+b')
        except OSError as error:
            raise EditError('unavailable', 'Task archive storage unavailable') from error
        try:
            total, used = 0, set()
            with ZipFile(spool, 'w', ZIP_DEFLATED, compresslevel=6, allowZip64=False) as archive:
                for item in files:
                    info = ZipInfo(archive_name(item['filename'], item['id'], used), (1980, 1, 1, 0, 0, 0))
                    info.compress_type = ZIP_DEFLATED
                    info.create_system = 3
                    info.external_attr = 0o100600 << 16
                    size, digest = 0, sha256()
                    with open_content(item['id']) as source, archive.open(info, 'w') as target:
                        while chunk := source.read(65536):
                            size += len(chunk)
                            total += len(chunk)
                            if size > max_file_bytes or total > max_bytes:
                                raise EditError('too_large', 'Task attachment archive exceeds limit')
                            target.write(chunk)
                            digest.update(chunk)
                    if size != item['size'] or digest.hexdigest() != item['sha256']:
                        raise EditError('conflict', 'Task attachment bytes failed integrity verification')
            spool.seek(0)
            return spool
        except BaseException as error:
            spool.close()
            if isinstance(error, EditError):
                raise
            if isinstance(error, LookupError):
                raise EditError('conflict', 'Task attachments changed; retry download') from error
            if isinstance(error, (OSError, ValueError)):
                raise EditError('unavailable', 'Task archive storage unavailable') from error
            raise
