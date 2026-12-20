# SPDX-License-Identifier: GPL-3.0-only
"""Exact source-locked short PNG preview for the Tokyo Dark audited option."""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from . import short_png as fixed


PROFILE = ('profile_tokyo_dark_combined:en-windows-audited-short-png-previews', '1.11.0')
CODEC = 'vn_tokyo_dark_selected:short-png-audited-preview'
TABLE = 'audited_short_png_slots.json'
TABLE_SHA256 = '95a27e4c403b5b7793ed6d056306363984b160be694a64b45762590b7457ca48'
PROFILE_COUNT = 492


def fingerprint(raw):
    return sha256(raw).hexdigest()


@lru_cache(maxsize=1)
def stock_slots():
    raw = Path(__file__).with_name(TABLE).read_bytes()
    if len(raw) > 256*1024 or fingerprint(raw) != TABLE_SHA256:
        fixed.refuse('The exact short PNG roster has changed')
    catalogue = json.loads(raw)
    if len(catalogue) != PROFILE_COUNT:
        fixed.refuse('The exact short PNG roster has changed')
    return catalogue


def structure(raw):
    records = fixed.chunks(raw)
    fixed_entries = b''.join(record for tag, _, record in records if tag not in (b'IDAT', fixed.PAD))
    padding = [payload for tag, payload, _ in records if tag == fixed.PAD]
    if len(padding) > 1 or any(any(value) for value in padding):
        fixed.refuse('Invalid fixed-length PNG padding')
    return fingerprint(fixed_entries)


def config_slot(config):
    if config.keys() != {'format', 'member'} or config['format'] != 'png' or type(config['member']) is not str:
        fixed.refuse('Choose an exact audited Tokyo Dark PNG member')
    slot = stock_slots().get(config['member'])
    if slot is None:
        fixed.refuse('This PNG is outside the audited fixed-length scope')
    return slot


def check_output(original, revised, config):
    size, pin, layout = config_slot(config)
    if len(original) != size or fingerprint(original) != pin or structure(original) != layout:
        fixed.refuse('The exact original PNG does not match the audited stock slot')
    if len(revised) != size or structure(revised) != layout:
        fixed.refuse('The approved PNG must preserve its original native layout and byte length')
    before_size, before = fixed.pixels(original)
    after_size, after = fixed.pixels(revised)
    if before_size != after_size or before[3::4] != after[3::4]:
        fixed.refuse('Keep the exact original dimensions and alpha channel')


class TokyoAuditedShortPng(fixed.TokyoShortPng):
    def validate_config(self, config):
        config_slot(config)

    def decode(self, raw, config):
        size, _pin, layout = config_slot(config)
        if len(raw) != size or structure(raw) != layout:
            fixed.refuse('The PNG must preserve its exact native layout and byte length')
        return super().decode(raw, {'format': 'png'})

    def encode(self, document, replacements, config):
        size, pin, _layout = config_slot(config)
        if len(document.raw) != size or fingerprint(document.raw) != pin:
            fixed.refuse('Use the exact stock PNG to prepare an approved preview')
        output = super().encode(document, replacements, {'format': 'png'})
        check_output(document.raw, output, config)
        return output
