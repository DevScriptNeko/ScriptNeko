# SPDX-License-Identifier: GPL-3.0-only
"""Project one caption without changing native choice callbacks or saved keys."""

from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
import re
from unicodedata import category

from scriptneko.sdk import ArchiveIndex, Document, FormatError, GameAssetError, Unit

from .archive import XP3ArchiveCodec
from .scenario import MAX_BYTES, MAX_UNITS
from .seven_days_violet_guard import CONFIG as VOICED_CONFIG, SevenDaysVoicedGameplayLines


ID = 'vn_kirikiri:seven-days-en-display-choice'
CONFIG = {'variant': 'seven-days-en-display-choice-v1'}
PACKAGE_ID = 'vn_kirikiri:seven-days-en-display-choice-package'
PACKAGE_SOURCE = 'data.xp3'
CHOICE_PATH = 'scenario/05-シズク特典なし.ks'
CHOICE_KEY = 'line-393-display-choice'
CHOICE_LINE = 392
CHOICE_SHA = '74263ef529014c938582e110ce1a5b645d417f4cccb25e4471f1336a7574d522'
ATTRIBUTE = 'snchoicedisplay'
OPTIONAL_CAPTION = re.compile(rf' {ATTRIBUTE}="(?P<caption>[^\[\]"\r\n]{{1,128}})"(?=\][ \t]*\r?\n$)')
ATTRIBUTE_MARKER = re.compile(rf'\b{ATTRIBUTE}\s*=', re.IGNORECASE)
STOCK_CAPTION = re.compile(r'\[setsel text="(?P<caption>[^\[\]"\r\n]{1,128})" ')
RENDERERS = {
    'gsys/scn/select.ks': (85, '4ef4c722ad36f8eb7d42108c1ab5423613b8df75549c3239352f5c7dc9564865',
                          '8b9323ffd9293bdae925220232cfff28cd4f129649de39704a96a4d63de74ea1'),
    'gsys/custom.ks': (155, '9719e1a3ecac6a6957c104a91481c72799c0c12bbfcdf8e4777cc6e7fd7eb8a5',
                       '783e13f0f3b428ed3b172dbec0c0d2031f960a1a020a13dab64ed6359c1feeae'),
}
RENDER_ARGUMENT = re.compile(r'(?<=, )elm\.text(?=\);[ \t]*(?:\r?\n)?$)')
RENDER_EXPRESSION = f'(elm.{ATTRIBUTE} === void ? elm.text : elm.{ATTRIBUTE})'
MAGIC = b'SNCD\x01'
PROJECTION_HEADER = len(MAGIC) + 32*len(RENDERERS)


def source_bytes(raw):
    return raw[PROJECTION_HEADER:] if raw.startswith(MAGIC) else raw


def renderer_pins(translated):
    return tuple(bytes.fromhex(values[2 if translated else 1]) for values in RENDERERS.values())


def projected(raw, pins):
    return MAGIC+b''.join(pins)+raw


def valid_caption(value):
    return (type(value) is str and 1 <= len(value) <= 128 and value.strip() == value
            and any(category(char)[0] in 'LN' for char in value)
            and not any(char in '"[]\\&%|<>' for char in value)
            and all(category(char)[0] in 'LMNP' or char == ' ' for char in value))


def choice(lines):
    if len(lines) <= CHOICE_LINE:
        return None
    line = lines[CHOICE_LINE]
    annotation = OPTIONAL_CAPTION.search(line)
    stock = OPTIONAL_CAPTION.sub('', line, count=1)
    if sha256(stock.encode('utf-16-le')).hexdigest() != CHOICE_SHA:
        return None
    match = STOCK_CAPTION.search(stock)
    if match is None or (annotation is not None and not valid_caption(annotation['caption'])):
        raise FormatError('choice', 'Unexpected pinned Seven Days choice encoding')
    return stock, match['caption'], annotation['caption'] if annotation else None


def texts(document):
    return [(unit.key, unit.source, unit.speaker, unit.gender) for unit in document.units]


class SevenDaysDisplayChoice(SevenDaysVoicedGameplayLines):
    format_id = ID

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Seven Days visual choice projection')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes:
            raise FormatError('format', 'Expected a Seven Days scenario byte stream')
        native = source_bytes(raw)
        baseline = SevenDaysVoicedGameplayLines().parse(native, VOICED_CONFIG)
        rows = native[2:].decode('utf-16-le').splitlines(keepends=True)
        found = choice(rows)
        marked = [index for index,line in enumerate(rows) if ATTRIBUTE_MARKER.search(line)]
        if marked and (marked != [CHOICE_LINE] or found is None or found[2] is None):
            raise FormatError('choice', 'The visual caption belongs to one verified native choice')
        if found is None:
            if native is not raw:
                raise FormatError('choice', 'A projected choice requires its verified native scenario')
            return replace(baseline, format_id=ID)
        if len(baseline.units) >= MAX_UNITS:
            raise FormatError('limit', 'Scenario contains too many editable spans')
        assert all(unit.key != CHOICE_KEY for unit in baseline.units)
        _, stock, display = found
        if native is raw or raw[len(MAGIC):PROJECTION_HEADER] != b''.join(renderer_pins(display is not None)):
            raise FormatError('choice', 'The choice and both rendering companions must agree')
        item = Unit(CHOICE_KEY, display if display is not None else stock, order=len(baseline.units))
        return replace(baseline, raw=raw, format_id=ID, units=baseline.units + (item,))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping) or document != self.parse(document.raw, config):
            raise FormatError('snapshot', 'Expected a verified Seven Days visual choice snapshot')
        changes = dict(translations)
        target = changes.pop(CHOICE_KEY, None)
        if CHOICE_KEY in translations and (not valid_caption(target)
                or not any(unit.key == CHOICE_KEY for unit in document.units)):
            raise FormatError('choice', 'Choice requires a bounded literal caption in the verified entry')
        adapter = SevenDaysVoicedGameplayLines()
        native = source_bytes(document.raw)
        output = adapter.render(adapter.parse(native, VOICED_CONFIG), changes, VOICED_CONFIG)
        if target is not None:
            rows = output[2:].decode('utf-16-le').splitlines(keepends=True)
            stock, original, _ = choice(rows)
            if target != original:
                ending = stock.index(']')
                stock = f'{stock[:ending]} {ATTRIBUTE}="{target}"{stock[ending:]}'
            rows[CHOICE_LINE] = stock
            output = b'\xff\xfe'+''.join(rows).encode('utf-16-le')
            output = projected(output,renderer_pins(target != original))
        elif native is not document.raw:
            output = document.raw[:PROJECTION_HEADER]+output
        if [(key, translations.get(key, value), speaker, gender) for key,value,speaker,gender in texts(document)] != texts(self.parse(output, config)):
            raise FormatError('choice', 'Caption export would change native unit identities')
        return output


def read_native(codec, source, index, member, config, limit):
    if member.size > limit:
        raise GameAssetError('limit', 'Seven Days companion member exceeds its verified limit')
    result = BytesIO()
    codec.read_member(source, index, member.key, result, config)
    return result.getvalue()


def renderer_edit(raw, row, before, after, *, translate):
    if sha256(raw).hexdigest() != before or not raw.startswith(b'\xff\xfe'):
        raise GameAssetError('choice', 'Seven Days renderer does not match its verified source state')
    lines = raw[2:].decode('utf-16-le').splitlines(keepends=True)
    if translate:
        changed = RENDER_ARGUMENT.sub(RENDER_EXPRESSION, lines[row], count=1)
    else:
        changed = lines[row].replace(RENDER_EXPRESSION,'elm.text',1)
    lines[row] = changed
    result = b'\xff\xfe'+''.join(lines).encode('utf-16-le')
    if sha256(result).hexdigest() != after:
        raise GameAssetError('choice', 'Seven Days drawing argument is outside its verified layout')
    return result


def bounded_replacement(stream):
    stream.seek(0)
    result = bytearray()
    limit = MAX_BYTES + PROJECTION_HEADER
    while block := stream.read(min(1024*1024, limit + 1 - len(result))):
        result.extend(block)
        if len(result) > limit:
            raise GameAssetError('limit', 'Seven Days choice scenario exceeds its verified limit')
    return bytes(result)


@dataclass(frozen=True)
class ChoiceSnapshot:
    native: ArchiveIndex
    scenario: str
    renderers: tuple
    pins: tuple


class SevenDaysDisplayChoicePackage:
    api_version = 2
    batch_read_api_version = 1
    codec_id = PACKAGE_ID
    scenario_path = CHOICE_PATH
    version = '1.0.0'
    can_write = True

    def __init__(self):
        self.archive = XP3ArchiveCodec()

    def scenario_format(self):
        return SevenDaysDisplayChoice(), CONFIG

    def validate_config(self, config):
        self.archive.validate_config(config)

    def validate_context(self, config, *, context):
        self.validate_config(config)

    def inspect(self, sources, config, *, context):
        self.validate_context(config,context=context)
        if set(sources) != {PACKAGE_SOURCE}:
            raise GameAssetError('choice', 'Expected the exact single-archive Seven Days package')
        source = sources[PACKAGE_SOURCE]
        index = self.archive.inspect(source,config)
        companions = {member.name:member for member in index.members if member.name in {self.scenario_path,*RENDERERS}}
        if set(companions) != {self.scenario_path,*RENDERERS}:
            raise GameAssetError('choice', 'Seven Days archive lacks a verified choice companion')
        scenario = companions[self.scenario_path]
        renderers = tuple(companions[name] for name in RENDERERS)
        pins = tuple(sha256(read_native(self.archive,source,index,member,config,256*1024)).digest()
                     for member in renderers)
        if pins not in (renderer_pins(False),renderer_pins(True)):
            raise GameAssetError('choice', 'Seven Days archive choice renderers are from an unknown edition')
        public = tuple(replace(member,size=member.size+PROJECTION_HEADER) if member==scenario else member
                       for member in index.members if member not in renderers)
        return ArchiveIndex(self.codec_id,public,ChoiceSnapshot(index,scenario.key,renderers,pins))

    def checked(self,sources,index,config,context):
        current = self.inspect(sources,config,context=context)
        if (type(index) is not ArchiveIndex or type(index.state) is not ChoiceSnapshot or index != current
                or (index.state.scenario,index.state.pins) != (current.state.scenario,current.state.pins)):
            raise GameAssetError('conflict', 'Seven Days native choice package changed')
        return current.state

    def read_member(self,sources,index,member_key,output,config,*,context):
        @contextmanager
        def single(key):
            yield output
        self.read_members(sources,index,(member_key,),single,config,context=context)

    def read_members(self,sources,index,member_keys,open_output,config,*,context):
        state = self.checked(sources,index,config,context)
        for key in member_keys:
            index.member(key)

        @contextmanager
        def collect(key):
            with open_output(key) as target:
                if key == state.scenario:
                    buffer = BytesIO()
                    yield buffer
                    target.write(projected(buffer.getvalue(),state.pins))
                else:
                    yield target

        self.archive.read_members(sources[PACKAGE_SOURCE],state.native,member_keys,collect,config)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        state = self.checked(sources,index,config,context)
        source, output = sources[PACKAGE_SOURCE], outputs[PACKAGE_SOURCE]
        for key in replacements:
            index.member(key)
        if state.scenario not in replacements:
            return self.archive.rebuild(source,state.native,replacements,output,config)
        candidate = bounded_replacement(replacements[state.scenario])
        member = state.native.member(state.scenario)
        stock = projected(read_native(self.archive,source,state.native,member,config,MAX_BYTES),state.pins)
        format_codec, format_config = self.scenario_format()
        before, after = (format_codec.parse(raw, format_config) for raw in (stock, candidate))
        if [(unit.key, unit.speaker, unit.gender) for unit in before.units] != [(unit.key, unit.speaker, unit.gender) for unit in after.units]:
            raise GameAssetError('choice', 'Seven Days choice companion export changed native unit identities')
        changes = {new.key: new.source for old,new in zip(before.units,after.units,strict=True) if old.source != new.source}
        if format_codec.render(before, changes, format_config) != candidate:
            raise GameAssetError('choice', 'Seven Days choice companion export changed unselected native content')
        native = dict(replacements)
        native[state.scenario] = BytesIO(source_bytes(candidate))
        if candidate[len(MAGIC):PROJECTION_HEADER] != stock[len(MAGIC):PROJECTION_HEADER]:
            translate = candidate[len(MAGIC):PROJECTION_HEADER] == b''.join(renderer_pins(True))
            for member,(row,original,adapted) in zip(state.renderers,RENDERERS.values(),strict=True):
                raw = read_native(self.archive,source,state.native,member,config,256*1024)
                old,new = (original,adapted) if translate else (adapted,original)
                native[member.key] = BytesIO(renderer_edit(raw,row,old,new,translate=translate))
        if bounded_replacement(replacements[state.scenario]) != candidate:
            raise GameAssetError('conflict', 'Seven Days projected scenario changed before rebuild')
        self.archive.rebuild(source,state.native,native,output,config)
        if bounded_replacement(replacements[state.scenario]) != candidate:
            raise GameAssetError('conflict', 'Seven Days projected scenario changed during rebuild')
