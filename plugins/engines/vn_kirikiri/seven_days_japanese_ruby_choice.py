# SPDX-License-Identifier: GPL-3.0-only
"""Expose the exact Japanese choice caption through the existing visual companion."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256

from . import seven_days_display_choice as visual
from .scenario import MAX_UNITS
from .seven_days_japanese_ruby_context import (
    ANCHOR_CONFIG,
    SevenDaysJapaneseRubyContextExactAnchors,
)
from scriptneko.sdk import Document, FormatError, Unit


CONFIG = {'variant': 'seven-days-ja-ruby-display-choice-v1'}
FORMAT = 'vn_kirikiri:seven-days-ja-ruby-display-choice'
PACKAGE = 'vn_kirikiri:seven-days-ja-ruby-display-choice-package'
SCENARIO = 'scenario/05-\u30b7\u30ba\u30af.ks'
LINE = 18761
UNIT_KEY = 'line-18761-display-choice'
STOCK_LINE_SHA256 = 'fe03eccb9ce0a10d0edce6c0f1fa2ce9230e0e6129cd9930072cb9299ed2b1f4'


def caption_line(native):
    rows = native[2:].decode('utf-16-le').splitlines(keepends=True)
    if len(rows) < LINE:
        raise FormatError('choice', 'Japanese choice is missing from this scenario')
    line = rows[LINE-1]
    annotation = visual.OPTIONAL_CAPTION.search(line)
    stock = visual.OPTIONAL_CAPTION.sub('', line, count=1)
    if sha256(stock.encode('utf-16-le')).hexdigest() != STOCK_LINE_SHA256:
        raise FormatError('choice', 'Japanese choice controls differ from the verified scenario')
    marked = [i for i, current in enumerate(rows, 1) if visual.ATTRIBUTE_MARKER.search(current)]
    caption = visual.STOCK_CAPTION.search(stock)
    if (caption is None or marked != ([LINE] if annotation else [])
            or annotation and not visual.valid_caption(annotation['caption'])):
        raise FormatError('choice', 'Unexpected Japanese choice caption marker')
    return rows, stock, caption['caption'], annotation['caption'] if annotation else None


class SevenDaysJapaneseRubyChoice:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact attached Japanese choice')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not raw.startswith(visual.MAGIC):
            raise FormatError('choice', 'The Japanese choice requires both verified render companions')
        native = visual.source_bytes(raw)
        document = SevenDaysJapaneseRubyContextExactAnchors().parse(native, ANCHOR_CONFIG)
        _, _, original, custom = caption_line(native)
        if raw[len(visual.MAGIC):visual.PROJECTION_HEADER] != b''.join(visual.renderer_pins(custom is not None)):
            raise FormatError('choice', 'The Japanese choice and its render companions are inconsistent')
        if len(document.units) >= MAX_UNITS:
            raise FormatError('limit', 'Scenario contains too many editable spans')
        item = Unit(UNIT_KEY, custom if custom is not None else original, order=len(document.units))
        return replace(document, raw=raw, format_id=FORMAT, units=document.units+(item,))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'Expected a verified Japanese choice and a translation mapping')
        if document != self.parse(document.raw, config):
            raise FormatError('snapshot', 'Japanese choice differs from the verified projection')
        native = visual.source_bytes(document.raw)
        base = SevenDaysJapaneseRubyContextExactAnchors()
        changes = dict(translations)
        custom = changes.pop(UNIT_KEY, None)
        if UNIT_KEY in translations and not visual.valid_caption(custom):
            raise FormatError('choice', 'The Japanese choice requires a bounded literal caption')
        output = base.render(base.parse(native, ANCHOR_CONFIG), changes, ANCHOR_CONFIG)
        if custom is None:
            candidate = document.raw[:visual.PROJECTION_HEADER]+output
        else:
            rows, stock, original, _ = caption_line(output)
            if custom != original:
                # The quoted target contains its own ruby tag. Insert at the outer delimiter.
                delimiter = stock.rfind(']')
                stock = f'{stock[:delimiter]} {visual.ATTRIBUTE}="{custom}"{stock[delimiter:]}'
            rows[LINE-1] = stock
            encoded = b'\xff\xfe'+''.join(rows).encode('utf-16-le')
            candidate = visual.projected(encoded, visual.renderer_pins(custom != original))
        expected = [(unit.key, translations.get(unit.key, unit.source), unit.speaker, unit.gender)
                    for unit in document.units]
        if expected != visual.texts(self.parse(candidate, config)):
            raise FormatError('choice', 'Japanese choice export would change source unit identities')
        return candidate


class SevenDaysJapaneseRubyChoicePackage(visual.SevenDaysDisplayChoicePackage):
    codec_id = PACKAGE
    scenario_path = SCENARIO

    def scenario_format(self):
        return SevenDaysJapaneseRubyChoice(), CONFIG
