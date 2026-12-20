# SPDX-License-Identifier: GPL-3.0-only
"""Conservative attribution of Ciconia's explicit bilingual name/quoted-line sequence."""
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, replace
import re

from scriptneko.sdk import Document, FormatError, Unit
from .ciconia_scenario import CiconiaXor84Scenario, CONFIG as STOCK_CONFIG, _targets

FORMAT='vn_ponscripter:ciconia-wh-en-authored-speaker'
VARIANT='ciconia-wh-en-xor84-paired-headings-v1'
CFG={'variant':VARIANT}
COLOR_CFG={'variant':'ciconia-wh-en-xor84-paired-headings-with-color-v2'}
JP_HEAD=re.compile(r'[ \t]*langjp【([^】\r\n]{1,40})】[ \t]*\Z')
EN_HEAD=re.compile(r'[ \t]*langen\^([^\^:]{1,36}):\^[ \t@\\]*\Z')
JP_QUOTE=re.compile(r'[ \t]*langjp(?:「[^」]*」|『[^』]*』)[ \t@\\]*\Z')
EN_QUOTE=re.compile(r'[ \t]*langen\^".*"\^[ \t@\\]*\Z')
UNIT_KEY=re.compile(r'line-([1-9][0-9]*)-control-[0-9]+\Z')


COLOR_JP = re.compile(r'[ \t]*langjp(?P<color>#[0-9A-Fa-f]{6})?[ \t]*【(?P<label>[^】\r\n]{1,40})】[ \t]*\Z')
COLOR_EN = re.compile(r'[ \t]*langen\^(?P<color>#[0-9A-Fa-f]{6})?(?P<label>[^\^:]{1,36}):\^[ \t@\\]*\Z')
RESET_JP = re.compile(r'[ \t]*langjp(?:「[^」]*」|『[^』]*』)(?:#FFFFFF)?[ \t@\\]*\Z')
RESET_EN = re.compile(r'[ \t]*langen\^".*"\^(?:#FFFFFF)?[ \t@\\]*\Z')

@dataclass(frozen=True,slots=True)
class Heading:
    key: str
    spoken: tuple[str,...]
    closed: bool = True

OPEN_CFG={'variant':'ciconia-wh-en-xor84-paired-headings-with-open-cues-v4'}

OPEN_JP = re.compile(r'[ \t]*langjp(?:「[^」\r\n]+|『[^』\r\n]+)[/][ \t]*\Z')
OPEN_EN = re.compile(r'[ \t]*langen\^"[^\^\r\n]*\^(?:\^[^\^\r\n]*\^|[@\\ \t]|#[0-9a-fA-F]{6})*[/][ \t]*\Z')

REPEATED_CFG={'variant':'ciconia-wh-en-xor84-paired-headings-with-explicit-repeats-v3'}

def continued_headings(lines, by_line, paired):
    by_label=defaultdict(set)
    for heading, speaker in paired.items():
        if not heading.closed:
            continue
        position=int(UNIT_KEY.fullmatch(heading.key)[1])-1
        english,=by_line[position]
        by_label[english.source].add(speaker)
    attributed={unit for heading in paired for unit in heading.spoken}
    for anchor,speaker in paired.items():
        if not anchor.closed:
            continue
        n=int(UNIT_KEY.fullmatch(anchor.key)[1])-1
        if n+4>=len(lines):
            continue
        original,=by_line[n]
        repeat=COLOR_EN.fullmatch(lines[n+3])
        spoken=by_line.get(n+4,())
        if (repeat is None or repeat['label']+':'!=original.source or by_label[original.source]!={speaker}
                or not RESET_EN.fullmatch(lines[n+4]) or not spoken
                or not spoken[0].source.startswith('"') or not spoken[-1].source.endswith('"')):
            continue
        labels=by_line.get(n+3,())
        if len(labels)!=1 or labels[0].source!=original.source or any(row.key in attributed for row in spoken):
            continue
        keys=tuple(row.key for row in spoken)
        yield Heading(labels[0].key,keys),speaker
        attributed.update(keys)


def require(valid,code,message):
    if not valid:
        raise FormatError(code,message)


def position(raw, units, *, colored=False, repeated=False, allow_open=False):
    try:
        lines=raw.decode('utf-8-sig',errors='strict').splitlines()
    except UnicodeError as error:
        raise FormatError('encoding','Ciconia speaker projection requires native UTF-8') from error
    by_line=defaultdict(list)
    for unit in units:
        key=UNIT_KEY.fullmatch(unit.key)
        require(key is not None,'choice_scope','Ciconia legacy unit coordinates changed')
        by_line[int(key[1])-1].append(unit)
    result={}
    for i in range(1,len(lines)-2):
        closed=True
        if colored:
            named=COLOR_EN.fullmatch(lines[i])
            authority=COLOR_JP.fullmatch(lines[i-1])
            if named is None or authority is None:
                continue
            if (named['color'] or '').casefold() != (authority['color'] or '').casefold():
                continue
            if not RESET_JP.fullmatch(lines[i+1]) or not RESET_EN.fullmatch(lines[i+2]):
                if not (allow_open and OPEN_JP.fullmatch(lines[i+1]) and OPEN_EN.fullmatch(lines[i+2])):
                    continue
                closed=False
            english_label,japanese_label=named['label'],authority['label']
        else:
            named=EN_HEAD.fullmatch(lines[i])
            authority=JP_HEAD.fullmatch(lines[i-1])
            if named is None or authority is None:
                continue
            if not JP_QUOTE.fullmatch(lines[i+1]) or not EN_QUOTE.fullmatch(lines[i+2]):
                continue
            english_label,japanese_label=named[1],authority[1]
        header=by_line.get(i,())
        spoken=by_line.get(i+2,())
        if (len(header)!=1 or header[0].source!=english_label+':' or not spoken
                or not spoken[0].source.startswith('"') or spoken[-1].source.endswith('"')!=closed):
            continue
        label=japanese_label.strip()
        if not label or not any(ch.isalpha() for ch in label):
            continue
        proof=Heading(header[0].key,tuple(u.key for u in spoken),closed)
        result[proof]=label
    if repeated:
        result.update(dict(continued_headings(lines,by_line,result)))
    return result


def image(document):
    require(type(document) is Document and document.format_id==FORMAT and type(document.raw) is bytes
            and type(document.units) is tuple and type(document.state) is tuple and not document.diagnostics
            and type(document.api_version) is int and document.api_version==1,'snapshot',
            'Ciconia requires an exact authored-speaker document')
    require(all(type(unit) is Unit for unit in document.units)
            and all(type(row) is Heading for row in document.state),'snapshot','Ciconia speaker snapshot was altered')
    return (document.raw,tuple((row.key,row.source,row.target,row.speaker,row.gender,row.order)
            for row in document.units),tuple((row.key,row.spoken,row.closed) for row in document.state))


class _PairedHeadings:
    api_version=1
    version='1.0.0'
    format_id=FORMAT

    def __init__(self,cancellation=None):
        self.stock=CiconiaXor84Scenario(cancellation)

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config) in (CFG,COLOR_CFG,REPEATED_CFG,OPEN_CFG),'config',
                'Select the exact Ciconia paired-speaker source contract')

    def parse(self,raw,config):
        self.validate_config(config)
        base=self.stock.parse(raw,STOCK_CONFIG)
        headings=position(self.stock._serialize(raw),base.units,colored=dict(config) in (COLOR_CFG,REPEATED_CFG,OPEN_CFG),
                          repeated=dict(config) in (REPEATED_CFG,OPEN_CFG),allow_open=dict(config)==OPEN_CFG)
        labels={key:label for group,label in headings.items() for key in group.spoken}
        units=tuple(replace(unit,speaker=labels[unit.key]) if unit.key in labels else unit for unit in base.units)
        return Document(FORMAT,raw,units,tuple(headings))

    def render(self,document,translations,config):
        self.validate_config(config)
        snapshot=image(document)
        base=self.parse(document.raw,config)
        require(image(base)==snapshot,'snapshot','Original Ciconia speaker snapshot differs')
        by_key={unit.key:unit for unit in base.units}
        changes=_targets(translations,by_key)
        require(image(document)==snapshot,'snapshot','Ciconia speaker snapshot changed while capturing edits')
        new_speakers={}
        for group in base.state:
            heading=changes.get(group.key,by_key[group.key].source)
            name=EN_HEAD.fullmatch('langen^'+heading+'^')
            require(name is not None and any(ch.isalpha() for ch in name[1]),'speaker_boundary',
                    'Keep the translated visible speaker heading and its original colon')
            first,last=group.spoken[0],group.spoken[-1]
            require(changes.get(first,by_key[first].source).startswith('"')
                    and changes.get(last,by_key[last].source).endswith('"')==group.closed,'speaker_boundary',
                    'Keep the opening and closing quotation marks of the explicitly attributed line')
            new_speakers.update({key:name[1].strip() for key in group.spoken})
        source=self.stock.parse(base.raw,STOCK_CONFIG)
        raw=self.stock.render(source,changes,STOCK_CONFIG)
        fresh=self.parse(raw,config)
        expected=[(u.key,changes.get(u.key,u.source),u.speaker) for u in base.units
                  if changes.get(u.key,u.source)]
        require([(u.key,u.source,u.speaker) for u in fresh.units]==expected,
                'speaker_boundary','The translated Ciconia text changed an authored speaker boundary')
        require(image(document)==snapshot,'snapshot','Ciconia speaker snapshot changed before export')
        return raw


EN_CLOSE = re.compile('[ \\t]*langen(?:\\^[^\\^"\\r\\n]+\\^@)*\\^[^\\^"\\r\\n]+"\\^(?P<end>[/\\\\])\\Z')

def closing_links(codec, document):
    native_lines = codec.stock._serialize(document.raw).decode('utf-8-sig').splitlines(keepends=True)
    lines = [line.rstrip('\r\n') for line in native_lines]
    by_line = defaultdict(list)
    for row in document.units:
        by_line[int(UNIT_KEY.fullmatch(row.key)[1]) - 1].append(row)
    links = {}
    for opening_group in document.state:
        if opening_group.closed:
            continue
        i = int(UNIT_KEY.fullmatch(opening_group.key)[1]) - 1
        ja_first, en_first, ja_last, en_last = lines[i + 1:i + 5]
        if not (ja_first.endswith('/') and en_first.endswith('/')):
            continue
        marker = ja_first.lstrip().removeprefix('langjp')[0]
        ja_end = {'「': '」', '『': '』'}[marker]
        en = EN_CLOSE.fullmatch(en_last)
        if en is None:
            continue
        ja = re.fullmatch(r'[ \t]*langjp[^「」『』\r\n]+(?P<quote>[」』])(?P<end>[/\\])', ja_last)
        if not ja or ja['quote'] != ja_end or ja['end'] != en['end']:
            continue
        preceding, following = by_line[i + 2], by_line[i + 4]
        if not following or any(row.speaker for row in following):
            continue
        speaker = preceding[0].speaker
        assert speaker and all(row.speaker == speaker for row in preceding)
        assert not any(row.source.startswith('"') for row in following) and following[-1].source.endswith('"')
        links.update({row.key: speaker for row in following})
    return links

CLOSING_CFG = {'variant': 'ciconia-wh-en-xor84-paired-headings-with-closed-continuations-v5'}


class CiconiaAuthoredSpeaker(_PairedHeadings):
    @staticmethod
    def validate_config(config):
        if config != CLOSING_CFG:
            _PairedHeadings.validate_config(config)

    def parse(self, raw, config):
        if config != CLOSING_CFG:
            return super().parse(raw, config)
        base = super().parse(raw, OPEN_CFG)
        extra = closing_links(self, base)
        units = tuple(replace(row, speaker=extra[row.key]) if row.key in extra else row for row in base.units)
        return replace(base, units=units)

    def render(self, document, translations, config):
        if config != CLOSING_CFG:
            return super().render(document, translations, config)
        snapshot = image(document)
        source = self.parse(document.raw, CLOSING_CFG)
        require(image(source) == snapshot, 'snapshot', 'Original closed quotation snapshot differs')
        base = super().parse(document.raw, OPEN_CFG)
        raw = super().render(base, translations, OPEN_CFG)
        fresh = super().parse(raw, OPEN_CFG)
        require(closing_links(self, base) == closing_links(self, fresh), 'speaker_boundary',
                'Keep both sides of the bilingual quotation boundary')
        require(image(document) == snapshot, 'snapshot', 'Closed quotation snapshot changed during export')
        return raw
