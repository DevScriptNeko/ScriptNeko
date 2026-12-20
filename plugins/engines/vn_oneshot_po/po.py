# SPDX-License-Identifier: GPL-3.0-only
"""Strict, inert subset of the locally observed one-line PO dialect.

No Ruby interpreter, Marshal runtime, game code or arbitrary expression runs.
"""
from dataclasses import dataclass
import json
import unicodedata
import zlib
import re

LIMIT=8*1024*1024
ROWS=50000
FIELD=16384

@dataclass(frozen=True,slots=True)
class Row:
    source:str
    target:str
    referenced:bool
    source_literal_safe:bool
    target_literal_safe:bool

def safe_literal(raw):
    """Accept only literal Unicode and escaped quotes shared by JSON and Ruby."""
    i=0
    while i<len(raw):
        if raw[i]==92:
            if i+1>=len(raw) or raw[i+1]!=34:return False
            i+=2
        else:i+=1
    return True

def split_source(text):
    if plain(text):return ('',text)
    if type(text) is not str:return None
    m=re.fullmatch(r'(@[A-Za-z0-9_]{1,62} )(.+)',text)
    if m and plain(m.group(2)):return m.group(1),m.group(2)
    return None

def plain(text):
    if type(text) is not str or not text or len(text)>FIELD or not text.strip():return False
    # Only human text in a narrow Unicode alphabet. Unknown control syntax and
    # every Ruby interpolation introducer are omitted, not guessed.
    punctuation=" .,!?;:'\"()\u2018\u2019\u201c\u201d\u2013\u2014\u2026\u00a1\u00bf-"
    return all(ch in punctuation or unicodedata.category(ch)[0] in ('L','M','N') for ch in text)

def literal(raw):
    try:value=json.loads(raw.decode('utf8','strict'))
    except (UnicodeError,ValueError,TypeError) as error:raise ValueError('invalid PO quoted literal') from error
    if type(value) is not str or len(value)>FIELD:raise ValueError('invalid PO literal size')
    # The game's loader evaluates quoted lines as Ruby. Never accept a source
    # or an existing target whose decoded form can trigger interpolation.
    if any(x in value for x in ('#{','#$','#@')):raise ValueError('unsafe Ruby interpolation')
    try:value.encode('utf8','strict')
    except UnicodeError as error:raise ValueError('invalid Unicode literal') from error
    return value

def parse(raw,*,require_hash_free=False):
    if type(raw) is not bytes or len(raw)>LIMIT or raw.startswith(b'\xef\xbb\xbf'):
        raise ValueError('invalid PO source size or byte order mark')
    if b'\r' in raw.replace(b'\r\n',b''):
        raise ValueError('bare carriage returns differ from the loader line grammar')
    raw.decode('utf8','strict');result={};pending=None;referenced=False;state='idle'
    for physical in raw.splitlines(keepends=True):
        line=physical.rstrip(b'\r\n')
        if len(line)>FIELD*8:raise ValueError('PO line too long')
        if line.startswith(b'msgid '):
            # The game commits the preceding pair only on a separator line.
            if state!='idle':raise ValueError('PO pair is missing a separator')
            pending=literal(line[6:]);source_literal_safe=safe_literal(line[6:]);state='id'
            if require_hash_free and '#' in pending:raise ValueError('unsafe output slot literal')
        elif line.startswith(b'msgstr '):
            if state!='id':raise ValueError('orphan or duplicate PO target')
            target=literal(line[7:]);state='done'
            if require_hash_free and '#' in target:raise ValueError('unsafe output slot literal')
            code=zlib.crc32(pending.encode('utf8'))
            if code in result:raise ValueError('duplicate PO key or CRC collision')
            result[code]=Row(pending,target,referenced,source_literal_safe,safe_literal(line[7:]));pending=None;referenced=False
            if len(result)>ROWS:raise ValueError('too many PO rows')
        elif not line or line.startswith(b'#'):
            if state=='id':raise ValueError('PO separator splits an entry')
            state='idle'
            if line.startswith(b'#: '):referenced=True
        else:
            raise ValueError('unsupported multiline or PO command')
    if state=='id':raise ValueError('incomplete PO entry')
    return result

def quote(text):
    if not plain(text):raise ValueError('target is outside the safe literal subset')
    # JSON string escapes emitted for this subset consist only of escaped
    # double quotes; '#', backslashes and all controls are excluded above.
    encoded=json.dumps(text,ensure_ascii=False).encode('utf8','strict')
    if b'#' in encoded:raise ValueError('Ruby interpolation is not admitted')
    return encoded

def quote_parts(prefix,body):
    if not plain(body) or split_source(prefix+body)!=(prefix,body):
        raise ValueError('unsafe portrait prefix or text')
    encoded=json.dumps(prefix+body,ensure_ascii=False).encode('utf8','strict')
    if b'#' in encoded:raise ValueError('Ruby interpolation is not admitted')
    return encoded
