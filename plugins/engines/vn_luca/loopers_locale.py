# SPDX-License-Identifier: GPL-3.0-only
"""Explicit Japanese and Simplified Chinese LOOPERS source projections."""
from collections.abc import Mapping

from scriptneko.sdk import Document, NativePackageContext, Unit

from .archive import _fail
from .loopers_dialogue import (MAGIC, MAX_VOICE_BYTES, MESSAGE, U16, U32, editable,
                               fail, local_branches, records, unpack)
from .loopers_titles_story import LoopersEnglishTitlesStory, editor_index
from .lunaria_locales import segments
from .script import _Field, _read_string, _record_fields
from .voice_dialogue import LucaVoiceDialogue

LOCALES = {'ja': ('jp', 0), 'zh-Hans': ('cn', 2)}


def voice_labels(raw, count, column):
    position = U32.size
    labels = []
    for _ in range(count):
        for i in range(3):
            end = raw.find(b'\0', position, min(position+240, MAX_VOICE_BYTES))
            if end<=position:
                fail('variant','Invalid LOOPERS localized voice label extent')
            if i==column:
                try:
                    name=raw[position:end].decode('utf8')
                except UnicodeError:
                    fail('encoding','LOOPERS voice display name is not UTF-8')
                if not name.isprintable() or len(name)>120:
                    fail('variant','Invalid LOOPERS localized voice label')
                labels.append(name)
            position=end+1
    return labels


class LoopersLocaleDialogue:
    api_version = 1
    version = '1.0.0'

    def __init__(self, locale):
        self.language, self.column = LOCALES[locale]
        self.format_id = 'vn_luca:loopers-localized-dialogue-'+locale.lower()
        self.config = {'variant': 'loopers-localized-chapters-v1-'+locale.lower()}

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config)!=self.config:
            fail('config','Select the exact LOOPERS localized story fields')

    def editable(self, source, target):
        if type(target) is not str or not target:
            return False
        before_controls, before=segments(source,self.column==0)
        after_controls, after=segments(target,self.column==0)
        return before_controls==after_controls and all(
            bool(a)==bool(b) and '@' not in a and '@' not in b and (not a or editable(a,b))
            for a,b in zip(before,after,strict=True))

    def _titles(self, raw, native, rows):
        if len(rows)!=51:
            fail('variant','LOOPERS requires the complete original title triplet table')
        units,fields=[],[]
        for i,row in enumerate(rows):
            native_id=201+i
            if (row.opcode!=29 or row.stop-row.params<6
                    or U16.unpack_from(native,row.params)[0]!=native_id):
                fail('variant','LOOPERS title identifiers or record framing changed')
            end,(_lang,start,stop,encoding,value)=_read_string(native,row.params+2,row.stop,'utf-16-le','title')
            if end!=row.stop or not value or not self.editable(value,value):
                fail('variant','LOOPERS title text has an unexpected layout')
            if i%3==self.column:
                key=f'title-{native_id}'
                units.append(Unit(key,value,order=i))
                fields.append(_Field(key,start,stop,encoding,value))
        return Document(self.format_id,raw,tuple(units),(rows,{},tuple(fields)))

    def parse(self, raw, config):
        self.validate_config(config)
        prefix,native,(english_voice_names,base,masks)=unpack(raw)
        rows=records(native)
        if rows and rows[0].opcode==29:
            return self._titles(raw,native,rows)
        # The fixed LOOPERS projection prefix ends with its original voice table.
        names=voice_labels(prefix[len(MAGIC)+U32.size:],len(english_voice_names),self.column)
        branches=local_branches(native,rows)
        units,fields=[],[]
        for i,row in enumerate(rows):
            if row.opcode!=MESSAGE:
                continue
            voice,=U16.unpack_from(native,row.params)
            if voice and not base<=voice<base+len(masks):
                fail('voice','LOOPERS message voice ID is outside the original roster')
            mask=masks[voice-base] if voice else 0
            voice_slot=mask.bit_length()-1 if mask.bit_count()==1 else None
            for lang,start,end,encoding,value in _record_fields(native,row.params,row.stop,MESSAGE):
                if lang!=self.language or not value:
                    continue
                if encoding!='utf-16-le' or not self.editable(value,value):
                    fail('variant','LOOPERS original localized message uses an unexpected layout')
                markers,_=segments(value,self.column==0)
                name=markers[0][1:-1]
                speaker=names[voice_slot] if voice_slot is not None else None
                generic=voice_slot is not None and english_voice_names[voice_slot] in ('Misc (Male)','Misc (Female)')
                if (not speaker or generic) and name.isprintable() and any(c.isalpha() for c in name):
                    speaker=name
                key=f'message-{i:06d}'
                units.append(Unit(key,value,speaker=speaker,order=i))
                fields.append(_Field(key,start,end,encoding,value))
        return Document(self.format_id,raw,tuple(units),(rows,branches,tuple(fields)))

    render=LucaVoiceDialogue.render


class LoopersLocaleStory(LoopersEnglishTitlesStory):
    def __init__(self, locale):
        super().__init__()
        self.source_locale=locale
        self.codec_id='vn_luca:loopers-localized-story-'+locale.lower()
        self.config={'variant':'loopers-localized-story-v1-'+locale.lower()}
        self.dialogue=LoopersLocaleDialogue(locale)

    def validate_config(self, config):
        if not isinstance(config,Mapping) or dict(config)!=self.config:
            _fail('config','Select the exact LOOPERS localized story package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale!=self.source_locale:
            _fail('context','LOOPERS archive requires the selected native source locale')

    def baseline_context(self, context):
        return NativePackageContext('en',context.target_locale)

    def document_codec(self):
        return self.dialogue,self.dialogue.config


class LoopersPublishedLocaleStory(LoopersLocaleStory):
    def __init__(self, locale):
        super().__init__(locale)
        self.codec_id = "vn_luca:loopers-localized-editor-story-" + locale.lower()
        self.config = {"variant": "loopers-localized-editor-story-v1-" + locale.lower()}

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        base = LoopersLocaleStory(self.source_locale)
        index, archive, scenes, metadata, marker, labels = base.snapshot(sources, base.config, context)
        return editor_index(self.codec_id, index), archive, scenes, metadata, marker, labels
