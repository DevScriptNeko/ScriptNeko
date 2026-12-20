"""Bounded sample serialization shared by authoring, storage and project reads."""
import base64
import binascii
from hashlib import sha256
from scriptneko.formats.text import Text
from scriptneko.formats.contracts import FormatError
from .projects import ProjectError

MAX_SAMPLE_BYTES = 8 * 1024 * 1024
ENCODINGS = ('utf-8', 'cp1250', 'cp1252', 'shift_jis', 'cp932', 'utf-16-le', 'utf-16-be', 'utf-32-le', 'utf-32-be', 'iso-8859-1')
BINARY_SAMPLE_FORMATS = frozenset(('xlsx', 'xls', 'ods'))


def validate_sample_content(content, template_type, *, max_bytes=None):
    """template_type discriminates literal text from canonical binary base64."""
    if not isinstance(content, str):
        raise ProjectError('invalid', 'Sample content must be a string')
    bound = MAX_SAMPLE_BYTES if max_bytes is None else max_bytes
    if template_type in BINARY_SAMPLE_FORMATS:
        if len(content) > ((bound + 2) // 3) * 4:
            raise ProjectError('too_large', 'Sample exceeds 8 MiB')
        try:
            raw = base64.b64decode(content, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ProjectError('invalid', 'Binary sample must contain canonical base64') from error
        if base64.b64encode(raw).decode('ascii') != content:
            raise ProjectError('invalid', 'Binary sample must contain canonical base64')
        if len(raw) > bound:
            raise ProjectError('too_large', 'Sample exceeds 8 MiB')
        return raw
    try:
        if len(content) > bound or len(content.encode('utf-8')) > bound:
            raise ProjectError('too_large', 'Sample text exceeds 8 MiB')
    except UnicodeError as error:
        raise ProjectError('invalid', 'Sample must contain valid Unicode') from error
    return None


def sample_bytes(content, template_type, config, *, max_bytes=None):
    bound = MAX_SAMPLE_BYTES if max_bytes is None else max_bytes
    raw = validate_sample_content(content, template_type, max_bytes=bound)
    if raw is not None:
        return raw
    try:
        raw = content.encode(config.get('encoding', 'utf-8'))
    except (UnicodeError, LookupError, TypeError) as error:
        raise ProjectError('invalid', 'Sample cannot be encoded with the recipe encoding') from error
    if len(raw) > bound:
        raise ProjectError('too_large', 'Encoded sample exceeds 8 MiB')
    return raw


def decode_sample(raw, encoding='utf-8', template_type=None):
    if not isinstance(encoding, str) or encoding not in ENCODINGS:
        raise ProjectError('invalid', 'Unsupported text encoding')
    if not isinstance(raw, bytes):
        raise ProjectError('invalid', 'Expected sample bytes')
    if len(raw) > MAX_SAMPLE_BYTES:
        raise ProjectError('too_large', 'Sample exceeds 8 MiB')
    if template_type in BINARY_SAMPLE_FORMATS:
        return dict(content=base64.b64encode(raw).decode('ascii'), encoding=None,
                    size=len(raw), sha256=sha256(raw).hexdigest())
    try:
        text = Text.decode(raw, {'encoding': encoding})
    except FormatError as error:
        raise ProjectError('invalid', 'Cannot decode sample; select its text encoding') from error
    return dict(content=text.content, encoding=text.encoding, size=len(raw), sha256=sha256(raw).hexdigest())
