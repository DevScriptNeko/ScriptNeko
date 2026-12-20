# SPDX-License-Identifier: GPL-3.0-only
"""One atomic UniScript document whose native text and display names share a projection."""

from collections.abc import Mapping
from dataclasses import replace
from io import BytesIO

from scriptneko.sdk import Document, FormatError

from .cast_name_table import BustafellowsNames, LIMIT, OPTIONS
from .format import BustafellowsText, MAX_TEXT, TEXT_COUNT, project, unpack_projection
from .package import BustafellowsPackage, LIMITS, NAMES, fail, independent, size


class BustafellowsStoryAndNames(BustafellowsText):
    format_id = 'vn_uniscript:bustafellows-story-and-cast-names'

    def parse(self, raw, config):
        story = super().parse(raw,config)
        names = BustafellowsNames().parse(story.state.source_parts[2],OPTIONS)
        names_units = tuple(replace(unit,order=TEXT_COUNT+unit.order) for unit in names.units)
        return Document(self.format_id,raw,(*story.units,*names_units),(story,names))

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected the captured UniScript story and cast names')
        baseline = self.parse(document.raw,config)
        if not (document==baseline and document.state==baseline.state):
            raise FormatError('snapshot','UniScript story and cast snapshot changed')
        edits = dict(translations)
        story,names = baseline.state
        name_keys={unit.key for unit in names.units}
        physical=BustafellowsText().render(story,{k:v for k,v in edits.items() if k not in name_keys},config)
        native,script,original_names,charset=unpack_projection(physical)
        renamed=BustafellowsNames().render(names,{k:v for k,v in edits.items() if k in name_keys},OPTIONS)
        return project(native,script,renamed,charset) if renamed != original_names else physical


class BustafellowsCastStoryPackage(BustafellowsPackage):
    codec_id = 'vn_uniscript:bustafellows-story-and-cast-package'

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        self.validate_context(config,context=context)
        if not isinstance(replacements,Mapping) or set(replacements)-{'text'}:
            fail('mapping','Invalid UniScript story and cast replacement')
        if not replacements:
            super().rebuild(sources,index,replacements,outputs,config,context=context)
            return
        if (not isinstance(outputs,Mapping) or set(outputs)!=set(LIMITS)
                or not independent((*sources.values(),*outputs.values(),*replacements.values()))
                or any(size(sink) for sink in outputs.values())):
            fail('stream','UniScript rebuild requires independent empty outputs')
        captured,_=self.checked(sources,index)
        try:
            physical=self.capture(replacements['text'],MAX_TEXT+2*1024**2)
            native,script,renamed,charset=unpack_projection(physical)
            if len(renamed)>LIMIT:
                fail('limit','UniScript display names exceed the native size budget')
            BustafellowsNames().validate_physical_replacement(captured[NAMES],renamed)
        except FormatError as error:
            fail('literal',str(error))
        native_text=project(native,script,captured[NAMES],charset)
        with BytesIO(native_text) as text_replacement, BytesIO() as old_names:
            super().rebuild(sources,index,{'text':text_replacement},dict(outputs)|{NAMES:old_names},config,context=context)
            if old_names.getvalue()!=captured[NAMES]:
                fail('verify','Native story rebuilding changed its captured name dependency')
        self.emit(outputs[NAMES],renamed)
        self.checked(sources,index)
