# SPDX-License-Identifier: GPL-3.0-only
"""Project approved Japanese captions while preserving choice history and routing."""

from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from scriptneko.sdk import ArchiveIndex, Document, FormatError, GameAssetError, Unit

from . import seven_days_display_choice as visual
from .scenario import MAX_BYTES, MAX_UNITS
from .seven_days_japanese_matched_controls import (
    JapaneseMatchedChoice, JapaneseMatchedDisplay, JapaneseMatchedRuby,
)
from .seven_days_japanese_ruby_choice import LINE as LEGACY_LINE, SCENARIO as LEGACY_SCENARIO
from .seven_days_japanese_ruby_context import SevenDaysJapaneseRubyContextExactAnchors

FORMAT = 'vn_kirikiri:seven-days-ja-choice-cohort'
PACKAGE = 'vn_kirikiri:seven-days-ja-choice-cohort-package'
WITNESSES = json.loads(Path(__file__).with_name('seven_days_ja_choice_witnesses.json').read_text(encoding='utf-8'))
BASES = {cls.format_id: cls for cls in (
    JapaneseMatchedChoice, JapaneseMatchedDisplay, JapaneseMatchedRuby, SevenDaysJapaneseRubyContextExactAnchors,
)}


def choices(native, path):
    if len(native) > MAX_BYTES or not native.startswith(b'\xff\xfe'):
        raise FormatError('choice', 'Expected a bounded UTF-16LE Japanese scenario')
    try:
        lines = native[2:].decode('utf-16-le').splitlines(keepends=True)
    except UnicodeDecodeError as error:
        raise FormatError('choice', 'Invalid Unicode in Japanese scenario') from error
    witnesses = WITNESSES[path]['lines']
    if max(map(int, witnesses)) > len(lines):
        raise FormatError('choice', 'The Japanese scenario is missing a pinned caption')
    captions = {}
    for number, line in enumerate(lines, 1):
        witness = witnesses.get(str(number))
        marked = visual.ATTRIBUTE_MARKER.search(line)
        if witness is None:
            if marked and (path, number) != (LEGACY_SCENARIO, LEGACY_LINE):
                raise FormatError('choice', 'Unexpected Japanese caption annotation')
            continue
        annotation = visual.OPTIONAL_CAPTION.search(line)
        stock = visual.OPTIONAL_CAPTION.sub('', line, count=1)
        original = visual.STOCK_CAPTION.search(stock)
        if (sha256(stock.encode('utf-16-le')).hexdigest() != witness or original is None
                or bool(annotation) != bool(marked) or visual.ATTRIBUTE_MARKER.search(stock)
                or (annotation and not visual.valid_caption(annotation['caption']))):
            raise FormatError('choice', 'Japanese caption controls differ from the approved line')
        key = f'line-{number}-ja-choice-caption'
        captions[key] = (number, original['caption'], annotation['caption'] if annotation else None)
        lines[number - 1] = stock
    return lines, captions


def encode(lines):
    return b'\xff\xfe'+''.join(lines).encode('utf-16-le')


def mark_caption(stock, caption):
    end = stock.rfind(']')
    return f'{stock[:end]} {visual.ATTRIBUTE}="{caption}"{stock[end:]}'


def has_caption(native, path):
    lines, captions = choices(native, path)
    return any(custom is not None for _, _, custom in captions.values()) or (
        path == LEGACY_SCENARIO and bool(visual.ATTRIBUTE_MARKER.search(lines[LEGACY_LINE - 1]))
    )


def project_member(native, path):
    return visual.projected(native, visual.renderer_pins(has_caption(native, path)))


def base_raw(native, path):
    if path != LEGACY_SCENARIO:
        return native
    lines = native[2:].decode('utf-16-le').splitlines(keepends=True)
    active = bool(visual.ATTRIBUTE_MARKER.search(lines[LEGACY_LINE - 1]))
    return visual.projected(native, visual.renderer_pins(active))


class JapaneseChoiceCohort:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'scenario'}
                or type(config['scenario']) is not str or config['scenario'] not in WITNESSES):
            raise FormatError('choice', 'Expected one approved Japanese scenario identity')

    def parse(self, raw, config):
        self.validate_config(config)
        path = config['scenario']
        if type(raw) is not bytes or not raw.startswith(visual.MAGIC):
            raise FormatError('choice', 'Expected an archive-projected Japanese scenario')
        native = visual.source_bytes(raw)
        lines, captions = choices(native, path)
        if raw != project_member(native, path):
            raise FormatError('choice', 'The caption projection does not match the scenario')
        specification = WITNESSES[path]['base']
        base = BASES[specification['codec_id']]().parse(base_raw(encode(lines), path), specification['config'])
        claimed = {int(unit.key.split('-', 2)[1]) for unit in base.units}
        if claimed.intersection(number for number, _, _ in captions.values()) or len(base.units)+len(captions) > MAX_UNITS:
            raise FormatError('choice', 'Japanese caption overlaps an existing editable unit')
        units = tuple(Unit(key, original if custom is None else custom, order=len(base.units)+index)
                      for index, (key, (_, original, custom)) in enumerate(captions.items()))
        return replace(base, raw=raw, format_id=FORMAT, units=base.units+units, state=base)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'Expected a verified Japanese caption projection')
        checked = self.parse(document.raw, config)
        if document != checked:
            raise FormatError('snapshot', 'Japanese caption projection changed')
        path = config['scenario']
        _, captions = choices(visual.source_bytes(document.raw), path)
        if any(key in translations and not visual.valid_caption(translations[key]) for key in captions):
            raise FormatError('choice', 'Japanese choice requires a bounded literal caption')
        specification = WITNESSES[path]['base']
        base_changes = {key: value for key, value in translations.items() if key not in captions}
        base = BASES[specification['codec_id']]()
        base_output = base.render(checked.state, base_changes, specification['config'])
        output_lines, _ = choices(visual.source_bytes(base_output), path)
        for key, (number, original, custom) in captions.items():
            value = translations.get(key, custom)
            if value is not None and value != original:
                output_lines[number - 1] = mark_caption(output_lines[number - 1], value)
        result = project_member(encode(output_lines), path)
        expected = [(unit.key, translations.get(unit.key, unit.source), unit.speaker, unit.gender) for unit in document.units]
        if expected != visual.texts(self.parse(result, config)):
            raise FormatError('choice', 'Japanese caption export changes source unit identities')
        return result


@dataclass(frozen=True)
class CohortSnapshot:
    native: ArchiveIndex
    scenarios: tuple
    renderers: tuple
    active: bool


class JapaneseChoiceCohortPackage(visual.SevenDaysDisplayChoicePackage):
    codec_id = PACKAGE

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        if set(sources) != {visual.PACKAGE_SOURCE}:
            raise GameAssetError('choice', 'Expected the exact single-archive Seven Days package')
        source = sources[visual.PACKAGE_SOURCE]
        index = self.archive.inspect(source, config)
        required = WITNESSES.keys() | visual.RENDERERS.keys()
        by_name = {member.name: member for member in index.members if member.name in required}
        if by_name.keys() != required:
            raise GameAssetError('choice', 'Japanese choice members or renderer companions are missing')
        scenarios = tuple((by_name[name].key, name) for name in WITNESSES)
        renderers = tuple(by_name[name] for name in visual.RENDERERS)
        pins = tuple(sha256(visual.read_native(self.archive, source, index, member, config, 256*1024)).digest()
                     for member in renderers)
        if pins not in (visual.renderer_pins(False), visual.renderer_pins(True)):
            raise GameAssetError('choice', 'Japanese choice renderers are from an unknown edition')
        public = tuple(replace(member, size=member.size+visual.PROJECTION_HEADER) if member.name in WITNESSES else member
                       for member in index.members if member.name not in visual.RENDERERS)
        return ArchiveIndex(self.codec_id, public, CohortSnapshot(index, scenarios, renderers, pins == visual.renderer_pins(True)))

    def checked(self, sources, index, config, context):
        current = self.inspect(sources, config, context=context)
        if type(index) is not ArchiveIndex or type(index.state) is not CohortSnapshot or index != current or index.state != current.state:
            raise GameAssetError('conflict', 'Japanese choice cohort changed')
        return current.state

    def read_members(self, sources, index, member_keys, open_output, config, *, context):
        state = self.checked(sources, index, config, context)
        paths = dict(state.scenarios)
        for key in member_keys:
            index.member(key)

        @contextmanager
        def collect(key):
            with open_output(key) as target:
                if key not in paths:
                    yield target
                    return
                buffer = BytesIO()
                yield buffer
                projected = project_member(buffer.getvalue(), paths[key])
                if not state.active and projected.startswith(visual.MAGIC+b''.join(visual.renderer_pins(True))):
                    raise GameAssetError('choice', 'Japanese caption is missing its renderer companions')
                target.write(projected)

        self.archive.read_members(sources[visual.PACKAGE_SOURCE], state.native, member_keys, collect, config)

    def scenario_codec(self, path):
        return JapaneseChoiceCohort()

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        state = self.checked(sources, index, config, context)
        source, output = sources[visual.PACKAGE_SOURCE], outputs[visual.PACKAGE_SOURCE]
        for key in replacements:
            index.member(key)
        native = dict(replacements)
        any_annotations = False
        before_annotations = False
        checked_candidates = {}
        for key, path in state.scenarios:
            if key not in replacements and not state.active:
                continue
            member = state.native.member(key)
            stock = visual.read_native(self.archive, source, state.native, member, config, MAX_BYTES)
            annotated = has_caption(stock, path)
            before_annotations |= annotated
            if key not in replacements:
                any_annotations |= annotated
                continue
            candidate = visual.bounded_replacement(replacements[key])
            codec = self.scenario_codec(path)
            config_for_scenario = {'scenario': path}
            before, after = (codec.parse(raw, config_for_scenario) for raw in (project_member(stock, path), candidate))
            old = {unit.key: (unit.source, unit.speaker, unit.gender) for unit in before.units}
            new = {unit.key: (unit.source, unit.speaker, unit.gender) for unit in after.units}
            if tuple(old) != tuple(new) or any(old[key][1:] != value[1:] for key, value in new.items()):
                raise GameAssetError('choice', 'Japanese export changed source unit identities')
            changes = {key: value[0] for key, value in new.items() if value[0] != old[key][0]}
            if codec.render(before, changes, config_for_scenario) != candidate:
                raise GameAssetError('choice', 'Japanese export changed native content outside selected units')
            rewritten = visual.source_bytes(candidate)
            any_annotations |= has_caption(rewritten, path)
            checked_candidates[key] = candidate
            native[key] = BytesIO(rewritten)
        if before_annotations != state.active:
            raise GameAssetError('choice', 'Japanese captions and native renderer state disagree')
        if any_annotations != state.active:
            for member, (row, original, adapted) in zip(state.renderers, visual.RENDERERS.values(), strict=True):
                raw = visual.read_native(self.archive, source, state.native, member, config, 256*1024)
                previous, following = (original, adapted) if any_annotations else (adapted, original)
                native[member.key] = BytesIO(visual.renderer_edit(raw, row, previous, following, translate=any_annotations))
        for key, candidate in checked_candidates.items():
            if visual.bounded_replacement(replacements[key]) != candidate:
                raise GameAssetError('conflict', 'Japanese projected scenario changed before rebuild')
        self.archive.rebuild(source, state.native, native, output, config)
        for key, candidate in checked_candidates.items():
            if visual.bounded_replacement(replacements[key]) != candidate:
                raise GameAssetError('conflict', 'Japanese projected scenario changed during rebuild')
