"""Conservative pinned language-list update; not wired to any host/profile.

SPDX-License-Identifier: GPL-3.0-only
"""
from hashlib import sha256
from hmac import compare_digest
import json

MAX_BYTES=1024*1024
MAX_LANGUAGES=256

def _object_pairs(pairs):
    output={}
    for key,value in pairs:
        if key in output: raise ValueError('Duplicate JSON object key')
        output[key]=value
    return output

def _parse(text):
    try:
        value=json.loads(text,object_pairs_hook=_object_pairs,
                         parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Invalid JSON number')))
    except (ValueError,TypeError,RecursionError) as error:
        raise ValueError('Invalid language-list JSON') from error
    if type(value) is not dict or set(value)!={'languageDatas'} or type(value['languageDatas']) is not list:
        raise ValueError('Unqualified language-list schema')
    entries=value['languageDatas']
    if len(entries)>MAX_LANGUAGES: raise ValueError('Too many languages')
    names=set()
    for entry in entries:
        if (type(entry) is not dict or set(entry)!={'languageKey','imageName'}
                or type(entry['languageKey']) is not str or not 0<len(entry['languageKey'])<=200
                or type(entry['imageName']) is not str or len(entry['imageName'])>200):
            raise ValueError('Unqualified language entry')
        folded=entry['languageKey'].casefold()
        if folded in names: raise ValueError('Duplicate language key')
        names.add(folded)
    return value

def _array_close(text):
    # The validated root has exactly one array. Locate its closing bracket
    # outside strings without interpreting or rewriting any original bytes.
    quoted=False;escaped=False;depth=0;started=False
    for i,ch in enumerate(text):
        if quoted:
            if escaped: escaped=False
            elif ch=='\\': escaped=True
            elif ch=='"': quoted=False
            continue
        if ch=='"': quoted=True
        elif ch=='[':
            if started: raise ValueError('Nested arrays are not qualified')
            started=True;depth=1
        elif ch==']':
            if not started or depth!=1: raise ValueError('Unexpected array boundary')
            return i
    raise ValueError('Missing array boundary')

def add_polish(raw, *, expected_sha256):
    """Return original or augmented UTF-8 bytes; caller writes to a new file."""
    if type(raw) is not bytes or not 0<len(raw)<=MAX_BYTES: raise ValueError('Bounded immutable input required')
    if (type(expected_sha256) is not str or len(expected_sha256)!=64
            or any(ch not in '0123456789abcdef' for ch in expected_sha256)):
        raise ValueError('A lowercase SHA-256 source fingerprint is required')
    if not compare_digest(sha256(raw).hexdigest(),expected_sha256): raise ValueError('Source fingerprint differs')
    bom=b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
    try: text=raw[len(bom):].decode('utf-8','strict')
    except UnicodeError as error: raise ValueError('Language settings require UTF-8') from error
    original=_parse(text)
    languages=original['languageDatas']
    existing=[entry for entry in languages if entry['languageKey'].casefold()=='polish']
    if existing:
        if existing[0]['languageKey']!='Polish': raise ValueError('Conflicting Polish language key')
        return raw
    if len(languages)>=MAX_LANGUAGES: raise ValueError('No language capacity available')
    position=_array_close(text)
    fragment=(',' if languages else '')+'{"languageKey":"Polish","imageName":""}'
    result=bom+(text[:position]+fragment+text[position:]).encode('utf-8')
    if len(result)>MAX_BYTES: raise ValueError('Edited language settings exceed the byte budget')
    updated=_parse(result[len(bom):].decode('utf-8'))
    if updated['languageDatas']!=languages+[{'languageKey':'Polish','imageName':''}]:
        raise ValueError('Language-list update changed existing entries')
    return result
