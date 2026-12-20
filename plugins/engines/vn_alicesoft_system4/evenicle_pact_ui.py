# SPDX-License-Identifier: GPL-3.0-only
"""Local authoring for bounded visible text sprites in Evenicle's plaintext PACT."""
from collections.abc import Mapping
from hashlib import sha256
from struct import pack, unpack_from
from zlib import compress, decompressobj, error as ZlibError

from scriptneko.sdk import Document, FormatError, Unit

from .evenicle_pact_activity import LayoutError, parse


FORMAT = 'vn_alicesoft_system4:evenicle-pact-text-sprites'
CONFIG = {'variant':'evenicle-pact-6-7-plain-text-sprites'}
LIMIT = 128 * 1024
MAX_TEXT = 1024
RESERVED = frozenset('<>\\%\x00')


def unpack(raw):
    if type(raw) is not bytes or not 8 <= len(raw) <= LIMIT or len(raw) % 4:
        raise FormatError('layout','Invalid Evenicle PACT extent')
    length, = unpack_from('<I',raw)
    if not 12 <= length <= LIMIT:
        raise FormatError('limit','Invalid Evenicle PACT expanded extent')
    stream = decompressobj()
    try:
        expanded = stream.decompress(raw[4:],length+1)
    except ZlibError as error:
        raise FormatError('compression','Invalid Evenicle PACT zlib framing') from error
    if (len(expanded)!=length or not stream.eof or stream.unconsumed_tail
            or len(stream.unused_data)>3 or any(stream.unused_data)):
        raise FormatError('compression','Unexpected Evenicle PACT zlib boundary')
    return expanded


def carrier(plain):
    if not 12 <= len(plain) <= LIMIT:
        raise FormatError('limit','Evenicle PACT output exceeds its bound')
    raw = pack('<I',len(plain)) + compress(plain)
    raw += bytes(-len(raw)%4)
    if len(raw)>LIMIT:
        raise FormatError('limit','Compressed Evenicle PACT output exceeds its bound')
    return raw


def literal(value):
    return (type(value) is str and 0<len(value)<=MAX_TEXT and bool(value.strip()) and
            not RESERVED.intersection(value) and all(char.isprintable() or char in '\n\u3000' for char in value))


def locate(raw):
    plain = unpack(raw)
    try:
        version, tree = parse(plain)
    except LayoutError as error:
        raise FormatError('layout','Unsupported Evenicle PACT activity') from error
    result = []
    for span in tree.spans:
        if span.role!='sprite-text' or span.slot not in (1,2,3) or span.highlights or span.start==span.end:
            continue
        original = plain[span.start:span.end]
        try:
            value = original.decode('cp932','strict')
            if literal(value) and value.encode('cp932','strict')==original and len(original)<=MAX_TEXT:
                result.append((f'part-{span.part:03d}-state-{span.slot}',span,value))
        except UnicodeError:
            continue
    return plain,version,tree,tuple(result)


def protected_digest(plain, selected):
    digest = sha256()
    cursor = 0
    for _,span,_ in selected:
        digest.update(pack('<I',span.start-cursor))
        digest.update(plain[cursor:span.start])
        cursor = span.end
    digest.update(plain[cursor:])
    return digest.hexdigest()


class EveniclePactUI:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the exact plain Evenicle PACT text sprites')

    def parse(self, raw, config):
        self.validate_config(config)
        plain,version,_,selected = locate(raw)
        return Document(FORMAT,raw,tuple(Unit(key,value,order=index) for index,(key,_,value) in enumerate(selected)),
                        (version,protected_digest(plain,selected)))

    def render(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(replacements,Mapping):
            raise FormatError('snapshot','Evenicle PACT needs the original native document and a replacement mapping')
        baseline = self.parse(document.raw,config)
        if baseline!=document or baseline.state!=document.state:
            raise FormatError('snapshot','Evenicle PACT text snapshot changed')
        known = {unit.key:unit.source for unit in baseline.units}
        if replacements.keys()-known.keys():
            raise FormatError('key','Unknown or non-editable Evenicle PACT text sprite')
        plain,_,_,selected = locate(baseline.raw)
        segments = []
        cursor = 0
        for key,span,old in selected:
            value = replacements.get(key,old)
            if value==old:
                continue
            if not literal(value) or value.count('\n')!=old.count('\n'):
                raise FormatError('literal','Evenicle PACT text must preserve its line controls and contain no markup')
            try:
                native = value.encode('cp932','strict')
                if native.decode('cp932','strict')!=value:
                    raise UnicodeError('CP932 mapping is not canonical')
            except UnicodeError as error:
                raise FormatError('encoding','Evenicle PACT text is not representable in CP932') from error
            if len(native)>MAX_TEXT:
                raise FormatError('limit','Evenicle PACT literal exceeds its native slot bound')
            segments.extend((plain[cursor:span.start],native))
            cursor = span.end
        if not segments:
            return baseline.raw
        result = carrier(b''.join((*segments,plain[cursor:])))
        reopened = self.parse(result,config)
        if (reopened.state!=baseline.state or [(unit.key,unit.source) for unit in reopened.units] !=
                [(key,replacements.get(key,old)) for key,old in known.items()]):
            raise FormatError('layout','Evenicle PACT loader did not reopen only the selected text slots')
        return result
