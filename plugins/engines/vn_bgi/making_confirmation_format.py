# SPDX-License-Identifier: GPL-3.0-only
"""Source-pinned Making*Lovers native fallback confirmation text slots."""

from collections.abc import Mapping
from hashlib import sha256
from unicodedata import category

from scriptneko.sdk import Document, FormatError, Unit

from . import dsc


FORMAT = 'vn_bgi:making-lovers-confirmation-text'
CONFIG = {'variant':'making-lovers-confirmation-cp932-v1'}
STOCK_SHA = '3bed217f8e53e51f2ad1909e6a2f1646cb0589698f3718172149005875260f6e'
IMMUTABLE_SHA = 'be4cf3f8c0a787b9637155e0d8f4bdad8016173161bffc49624f660261cb977b'
SIZE = 9728
SLOTS = (0x23a2,0x23b9,0x23d0,0x23ed,0x2406,0x2423,0x2440,0x2457,
         0x2470,0x248f,0x24a6,0x24bf,0x24d6,0x24ed,0x2508,0x2527)


def field_bytes(text):
    if type(text) is not str or not text.strip() or any(category(char)[0]=='C' for char in text):
        raise FormatError('text','Confirmation text must be a nonempty single line')
    try:
        raw = text.encode('cp932')
    except UnicodeError as error:
        raise FormatError('encoding','Confirmation text requires CP932') from error
    if raw.decode('cp932') != text:
        raise FormatError('encoding','Confirmation text must round-trip in CP932')
    return raw


class MakingConfirmationText:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config','Select the exact Making*Lovers fallback confirmation format')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= 32768:
            raise FormatError('limit','Confirmation record exceeds the verified native size')
        envelope = dsc.decode(raw,self.cancellation)
        core = bytearray(envelope.data)
        if len(core) != SIZE:
            raise FormatError('layout','Confirmation program size differs from the verified edition')
        units = []
        for i, (start,end) in enumerate(zip(SLOTS,SLOTS[1:])):
            literal, terminator, padding = core[start:end].partition(b'\0')
            if not terminator or any(padding):
                raise FormatError('layout','Confirmation text requires a NUL and zero padding')
            try:
                source = literal.decode('cp932')
            except UnicodeError as error:
                raise FormatError('encoding','Confirmation source requires CP932') from error
            if field_bytes(source) != literal:
                raise FormatError('encoding','Confirmation source is outside the CP932 roundtrip subset')
            units.append(Unit(f'confirmation-{i+1:02d}',source,order=i))
            core[start:end] = bytes(end-start)
        if sha256(core).hexdigest() != IMMUTABLE_SHA:
            raise FormatError('layout','Confirmation program controls or sibling data changed')
        return Document(self.format_id, raw, tuple(units), envelope)

    def render(self, document, updates, config):
        if type(document) is not Document or not isinstance(updates, Mapping):
            raise FormatError('snapshot','Expected a native Making*Lovers confirmation document')
        original = self.parse(document.raw, config)
        if original != document or set(updates) - {unit.key for unit in original.units}:
            raise FormatError('snapshot','An unrecognized confirmation document or field was edited')
        core = bytearray(original.state.data)
        for (start,end), unit in zip(zip(SLOTS,SLOTS[1:]),original.units,strict=True):
            if unit.key not in updates or updates[unit.key] == unit.source:
                continue
            data = field_bytes(updates[unit.key])
            if len(data) >= end-start:
                raise FormatError('limit','Confirmation text does not fit its native CP932 slot')
            core[start:end] = data.ljust(end-start,b'\0')
        return dsc.encode(original.state,bytes(core),self.cancellation)


def verify_native_change(stock, edited):
    codec = MakingConfirmationText()
    if sha256(stock).hexdigest() != STOCK_SHA:
        return False
    before = codec.parse(stock,CONFIG)
    after = codec.parse(edited,CONFIG)
    updates = {new.key:new.source for old,new in zip(before.units,after.units,strict=True)
               if old.source != new.source}
    return bool(updates) and codec.render(before,updates,CONFIG) == edited
